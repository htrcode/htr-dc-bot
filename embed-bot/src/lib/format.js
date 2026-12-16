const EXISTING_BULLET = /^([•\-*]|\d+[.)]|✅|✔|🔹|▫)/u;

/** Turn each non-empty feature line into a bullet, unless it already has one. */
export function formatFeatures(raw) {
  if (!raw) return '';
  return raw
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => (EXISTING_BULLET.test(line) ? line : `• ${line}`))
    .join('\n');
}
