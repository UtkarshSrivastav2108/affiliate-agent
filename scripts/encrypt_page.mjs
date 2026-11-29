// Encrypt a page for the private admin dashboard (AES-256-GCM, key = PBKDF2-SHA256("user:password", salt, 310000)).
// Reads JSON {plaintext, secret} on stdin; writes JSON {salt, iv, data, iter} (base64; data = ciphertext||tag) to stdout.
// The browser decrypts with WebCrypto using the same parameters. Never logs the secret.
import { pbkdf2Sync, randomBytes, createCipheriv } from "node:crypto";
let input = "";
process.stdin.on("data", (c) => (input += c));
process.stdin.on("end", () => {
  const { plaintext, secret } = JSON.parse(input);
  const iter = 310000, salt = randomBytes(16), iv = randomBytes(12);
  const key = pbkdf2Sync(Buffer.from(secret, "utf8"), salt, iter, 32, "sha256");
  const c = createCipheriv("aes-256-gcm", key, iv);
  const data = Buffer.concat([c.update(Buffer.from(plaintext, "utf8")), c.final(), c.getAuthTag()]);
  process.stdout.write(JSON.stringify({ salt: salt.toString("base64"), iv: iv.toString("base64"), data: data.toString("base64"), iter }));
});
