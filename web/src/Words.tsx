/** Genie's words. The model marks bold text with **stars**, the only markup we have seen it use. */
export function Words({ text }: { text: string }) {
  // Splitting at the stars puts the bold parts at every second place.
  return text
    .split("**")
    .map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part));
}
