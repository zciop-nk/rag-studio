// Only a short-lived HMAC grant issued by the authenticated Python endpoint is accepted.
import { createHmac, timingSafeEqual } from "node:crypto";
import { issueSignedToken, presignUrl } from "@vercel/blob";
export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).end();
  const secret = process.env.UPLOAD_SIGNING_SECRET ?? "";
  if (secret.length < 32) return res.status(503).end();
  try {
    const grant = req.body?.grant;
    if (typeof grant !== "string" || grant.length > 2048) return res.status(403).end();
    const parts = grant.split(".");
    if (parts.length !== 2 || !/^[a-f0-9]{64}$/.test(parts[1])) return res.status(403).end();
    const [payload, signature] = parts;
    const expected = createHmac("sha256", secret).update(payload).digest();
    if (!timingSafeEqual(expected, Buffer.from(signature, "hex"))) return res.status(403).end();
    const data = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    if (!/^up_[a-f0-9]{32}$/.test(data.ticket) || data.pathname !== `projects/system/imports/${data.ticket}.rsproj` ||
        !Number.isSafeInteger(data.size) || data.size < 1 || data.size > 32 * 1024 * 1024 ||
        !Number.isSafeInteger(data.expires) || data.expires * 1000 <= Date.now() || data.expires * 1000 > Date.now() + 300000)
      return res.status(403).end();
    const options = { pathname: data.pathname, validUntil: data.expires * 1000, maximumSizeInBytes: data.size,
      allowedContentTypes: ["application/octet-stream"] };
    const token = await issueSignedToken({ ...options, operations: ["put"] });
    const { presignedUrl } = await presignUrl(token, { ...options, operation: "put", access: "private", allowOverwrite: false, addRandomSuffix: false });
    return res.status(200).json({ presignedUrl });
  } catch {
    return res.status(503).json({ error: "서명 발급 실패" });
  }
}
