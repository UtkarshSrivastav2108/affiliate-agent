// Counterpart of encrypt_page.mjs: reads JSON {blob:{salt,iv,data,iter}, secret} on stdin, writes the plaintext.
import { pbkdf2Sync, createDecipheriv } from "node:crypto";
let input = "";
process.stdin.on("data", (c) => (input += c));
process.stdin.on("end", () => {
  const { blob, secret } = JSON.parse(input);
  const salt = Buffer.from(blob.salt, "base64"), iv = Buffer.from(blob.iv, "base64"), all = Buffer.from(blob.data, "base64");
  const key = pbkdf2Sync(Buffer.from(secret, "utf8"), salt, blob.iter, 32, "sha256");
  const d = createDecipheriv("aes-256-gcm", key, iv);
  d.setAuthTag(all.subarray(all.length - 16));
  process.stdout.write(Buffer.concat([d.update(all.subarray(0, all.length - 16)), d.final()]).toString("utf8"));
});
