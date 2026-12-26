/** Genie's words. The models only use two kinds of markup: **bold**, and lists with a star or dash. */
export function Words({ text }: { text: string }) {
  // Splitting at the stars puts the bold parts at every second place.
  return text
    .replace(/^(\s*)[*-] /gm, "$1• ")
    .split("**")
    .map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part));
}
