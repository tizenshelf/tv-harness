import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import os from "node:os";
import path from "node:path";

function attribute(element, name) {
  const match = new RegExp(`\\s${name}="([^"]*)"`).exec(element);
  return match ? match[1] : "";
}

// What the harness needs from a Tizen config.xml.
export function readConfig(xml) {
  const widget = /<widget\b[^>]*>/.exec(xml)?.[0] || "";
  const application = /<tizen:application\b[^>]*>/.exec(xml)?.[0] || "";
  const content = /<content\b[^>]*>/.exec(xml)?.[0] || "";
  const services = [...xml.matchAll(/<tizen:service\b([^>]*)>([\s\S]*?)<\/tizen:service>/g)].map(
    ([, attributes, body]) => ({
      id: attribute(attributes, "id"),
      src: attribute(/<tizen:content\b[^>]*>/.exec(body)?.[0] || "", "src")
    })
  );
  return {
    version: attribute(widget, "version"),
    appId: attribute(application, "id"),
    packageId: attribute(application, "package"),
    start: attribute(content, "src") || "index.html",
    privileges: [...xml.matchAll(/<tizen:privilege\b[^>]*>/g)].map(([element]) =>
      attribute(element, "name")
    ),
    access: [...xml.matchAll(/<access\b[^>]*>/g)].map(([element]) => ({
      origin: attribute(element, "origin"),
      subdomains: attribute(element, "subdomains") === "true"
    })),
    services
  };
}

// A .wgt is unpacked once per content into the cache; a directory is used
// as it is.
export function openApp(input) {
  const source = path.resolve(input);
  let dir = source;
  if (statSync(source).isFile()) {
    const digest = createHash("sha256").update(readFileSync(source)).digest("hex").slice(0, 16);
    dir = path.join(os.homedir(), ".cache", "tv-harness", "apps", digest);
    if (!existsSync(path.join(dir, "config.xml"))) {
      mkdirSync(dir, { recursive: true });
      execFileSync("unzip", ["-q", "-o", source, "-d", dir]);
    }
  }
  const configFile = path.join(dir, "config.xml");
  if (!existsSync(configFile)) throw new Error(`No config.xml in ${input}`);
  return { dir, ...readConfig(readFileSync(configFile, "utf8")) };
}
