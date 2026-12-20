/** A file name from a URL, safe to join onto a folder: no slashes, no "..", no hidden files. */
export function isSafeName(name: string | undefined): name is string {
  return !!name && /^[A-Za-z0-9_][A-Za-z0-9 _.()-]*$/.test(name) && !name.includes('..');
}
