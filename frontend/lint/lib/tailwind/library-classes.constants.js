// The classes that no utility of Tailwind makes, and that a library, its styles or the style sheet
// of a drawing read by name, each a regular expression of the whole class.
export const libraryClasses = [
  // React Flow: an element that does not drag a node or pan the canvas.
  '^nodrag$',
  '^nopan$',
  // The names that the components of shadcn/ui give their styles to find them by.
  '^cn-input-otp$',
  '^cn-toast$',
  '^toaster$',
  // The face of a person: the parts that its style sheet moves and fades.
  '^human-face-(brows|eye-in|eye-out|mouth-in|mouth-out|speaking|pulse|flutter)$',
]
