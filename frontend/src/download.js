// A file the console hands to the browser to save (Phase 8, F4: People's selected rows; the risk scores' export too).
// The file's address outlives the click by a minute - a browser may fetch it after the click, so letting it go at once
// can lose the file (as the recovery codes' file, RecoveryCodes.jsx); the link itself is gone at once.
export const KEEP_URL_MS = 60_000;

export function saveFile(name, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), KEEP_URL_MS);
}
