"""Signs a Tizen app (.wgt) with test certificates made on this computer, which only these emulators trust.

The two signatures follow the W3C's "XML Digital Signatures for Widgets": the author signs every file,
and the distributor signs every file and the author's signature.
"""
import base64, hashlib, os, re, subprocess, threading, urllib.parse, zipfile

DSIG = "http://www.w3.org/2000/09/xmldsig#"
PROPERTIES = "http://www.w3.org/2009/xmldsig-properties"
WIDGET = "http://www.w3.org/ns/widgets-digsig"
SHA512 = "http://www.w3.org/2001/04/xmlenc#sha512"
RSA = "http://www.w3.org/2001/04/xmldsig-more#rsa-sha512"
SIGNATURE = re.compile(r"(author-signature|signature\d+)\.xml$")


def openssl(*arguments, data=None):
    return subprocess.run(["openssl", *arguments], input=data, check=True, capture_output=True).stdout


making = threading.Lock()


def roots(folder):
    """The author's and the distributor's root certificate, made the first time."""
    with making:  # versions that are prepared together ask for them at the same moment
        return made(folder)


def made(folder):
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for role in ("author", "distributor"):
        path = os.path.join(folder, role)
        if os.path.exists(path + ".pem"):
            continue
        name = "/O=tv-harness/CN=Emulator test %s" % role
        openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "3650", "-subj", name + " root",
                "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-keyout", path + "-root.key", "-out", path + "-root.pem")
        openssl("req", "-newkey", "rsa:2048", "-nodes", "-sha256", "-subj", name, "-keyout", path + ".key", "-out", path + ".csr")
        with open(path + ".ext", "w") as file:
            file.write("basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=codeSigning\n")
        openssl("x509", "-req", "-in", path + ".csr", "-CA", path + "-root.pem", "-CAkey", path + "-root.key", "-set_serial", "1",
                "-sha256", "-days", "3650", "-extfile", path + ".ext", "-out", path + ".new")
        os.replace(path + ".new", path + ".pem")
    return [os.path.join(folder, role + "-root.pem") for role in ("author", "distributor")]


def digest(data):
    return base64.b64encode(hashlib.sha512(data).digest()).decode()


def signature(role, files, folder):
    """The signature file of one role over {name: digest}."""
    ident = role.capitalize() + "Signature"
    values = {"profile": '<dsp:Profile URI="%s#profile"></dsp:Profile>' % WIDGET, "role": '<dsp:Role URI="%s#role-%s"></dsp:Role>' % (WIDGET, role),
              "identifier": "<dsp:Identifier></dsp:Identifier>"}
    properties = "".join('<SignatureProperty Id="%s" Target="#%s">%s</SignatureProperty>' % (name, ident, value) for name, value in values.items())
    # Written in canonical form already. A part that is hashed by itself names its namespace itself.
    block = '<Object%%s Id="prop"><SignatureProperties xmlns:dsp="%s">%s</SignatureProperties></Object>' % (PROPERTIES, properties)
    space = ' xmlns="%s"' % DSIG
    method = '<DigestMethod Algorithm="%s"></DigestMethod><DigestValue>%%s</DigestValue>' % SHA512
    references = "".join('<Reference URI="%s">%s</Reference>' % (urllib.parse.quote(name, safe=""), method % value) for name, value in files.items())
    references += '<Reference URI="#prop"><Transforms><Transform Algorithm="http://www.w3.org/2006/12/xml-c14n11"></Transform></Transforms>%s</Reference>' % (
        method % digest((block.replace("%s", space, 1)).encode()))
    info = ('<SignedInfo%s><CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"></CanonicalizationMethod>'
            '<SignatureMethod Algorithm="' + RSA + '"></SignatureMethod>' + references.replace("%", "%%") + "</SignedInfo>")
    path = os.path.join(folder, role)
    value = base64.b64encode(openssl("dgst", "-sha512", "-sign", path + ".key", data=(info % space).encode())).decode()
    chain = ""
    for certificate in (path + ".pem", path + "-root.pem"):
        with open(certificate) as file:
            body = re.search(r"-----BEGIN CERTIFICATE-----(.*?)-----END", file.read(), re.S).group(1)
        chain += "<X509Certificate>%s</X509Certificate>" % "".join(body.split())
    return ('<Signature%s Id="%s">%s<SignatureValue>%s</SignatureValue><KeyInfo><X509Data>%s</X509Data></KeyInfo>%s</Signature>'
            % (space, ident, info % "", value, chain, block.replace("%s", "", 1))).encode()


def sign(app, signed, folder):
    """Writes the app again with our signatures in place of those it had. The files are not packed: the way to the TV is
    this computer's own memory, and the TV has less to unpack."""
    roots(folder)
    digests = {}
    with zipfile.ZipFile(app) as source, zipfile.ZipFile(signed, "w") as out:
        for item in {item.filename: item for item in source.infolist()}.values():
            if item.is_dir() or SIGNATURE.match(item.filename):
                continue
            whole, copy = hashlib.sha512(), zipfile.ZipInfo(item.filename, item.date_time)
            copy.file_size = item.file_size
            with source.open(item) as data, out.open(copy, "w") as to:
                while part := data.read(1 << 20):
                    whole.update(part)
                    to.write(part)
            digests[item.filename] = base64.b64encode(whole.digest()).decode()
        author = signature("author", digests, folder)
        out.writestr("author-signature.xml", author)
        out.writestr("signature1.xml", signature("distributor", {"author-signature.xml": digest(author), **digests}, folder))
