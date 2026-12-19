#!/usr/bin/env python3
# gpu-probe.py: draws with OpenGL on $DISPLAY in the way the emulator does (GLX, a 3.2 core context, into
# a 1920x1080 framebuffer that is read back) and prints one line: the renderer, then the milliseconds
# per frame. Exit 1 with the reason when that does not work or the pixels are wrong. A driver that
# crashes ends only this process.
import ctypes as c, sys, threading, time

x, gl = c.CDLL("libX11.so.6"), c.CDLL("libGL.so.1")
x.XInitThreads()
P, I, U = c.c_void_p, c.c_int, c.c_uint
x.XOpenDisplay.restype = x.XRootWindow.restype = P
gl.glXGetProcAddressARB.restype = P
gl.glXChooseFBConfig.restype = c.POINTER(P)
gl.glXCreatePbuffer.restype = c.c_ulong
gl.glGetString.restype = c.c_char_p


def ints(*values):
    return (I * (len(values) + 1))(*values, 0)


def proc(name, result, *arguments):
    at = gl.glXGetProcAddressARB(name)
    return c.CFUNCTYPE(result, *arguments)(at) if at else sys.exit("no " + name.decode())


d = P(x.XOpenDisplay(None)) if x else None
if not d:
    sys.exit("no display")
n = I()
configs = gl.glXChooseFBConfig(d, x.XDefaultScreen(d), ints(0x8010, 4, 0x8011, 1, 8, 8, 9, 8, 10, 8, 11, 8, 12, 24, 13, 8), c.byref(n))
if not n.value:
    sys.exit("no configuration with depth and stencil")
config = P(configs[0])
context = proc(b"glXCreateContextAttribsARB", P, P, P, P, I, P)(d, config, None, 1, ints(0x2091, 3, 0x2092, 2, 0x9126, 1))
surface = gl.glXCreatePbuffer(d, config, ints(0x8041, 1920, 0x8040, 1080))
if not context or not gl.glXMakeContextCurrent(d, c.c_ulong(surface), c.c_ulong(surface), P(context)):
    sys.exit("no OpenGL 3.2 context")
pixels = (c.c_ubyte * (1920 * 1080 * 4))()


def draw(number):
    gl.glClearColor(c.c_float(number / 255), c.c_float(1), c.c_float(0), c.c_float(1))
    gl.glClear(0x4000)
    gl.glReadPixels(0, 0, 1920, 1080, 0x1908, 0x1401, pixels)
    if abs(pixels[0] - number) > 1 or bytes(pixels[-3:]) != b"\xff\x00\xff":
        sys.exit("wrong pixels")


texture, frame = U(), U()
gl.glGenTextures(1, c.byref(texture))
gl.glBindTexture(0x0DE1, texture)
gl.glTexImage2D(0x0DE1, 0, 0x8058, 1920, 1080, 0, 0x1908, 0x1401, None)
proc(b"glGenFramebuffers", None, I, P)(1, c.byref(frame))
proc(b"glBindFramebuffer", None, U, U)(0x8D40, frame)
proc(b"glFramebufferTexture2D", None, U, U, U, U, I)(0x8D40, 0x8CE0, 0x0DE1, texture, 0)
if proc(b"glCheckFramebufferStatus", U, U)(0x8D40) != 0x8CD5:
    sys.exit("no framebuffer")
begun = time.time()
for number in range(20):
    draw(number)


# what a booting TV does: each app's window is a pbuffer, made and dropped on another thread
def windows():
    other = P(proc(b"glXCreateContextAttribsARB", P, P, P, P, I, P)(d, config, P(context), 1, ints(0x2091, 3, 0x2092, 2, 0x9126, 1)))
    for number in range(40):
        size = (1920, 1080) if number % 2 else (1 + number, 1 + number)
        pbuffer = c.c_ulong(gl.glXCreatePbuffer(d, config, ints(0x8041, size[0], 0x8040, size[1])))
        if not pbuffer.value or not gl.glXMakeContextCurrent(d, pbuffer, pbuffer, other):
            return
        gl.glClear(0x4000)
        gl.glFinish()
        gl.glXMakeContextCurrent(d, c.c_ulong(0), c.c_ulong(0), None)
        gl.glXDestroyPbuffer(d, pbuffer)
    finished.append(True)


finished = []
thread = threading.Thread(target=windows)
thread.start()
thread.join()
if not finished:
    sys.exit("the windows of a TV cannot be made")
if gl.glGetError():
    sys.exit("an OpenGL error")
print("%s | %.1f ms" % (gl.glGetString(0x1F01).decode(), (time.time() - begun) / 20 * 1000))
