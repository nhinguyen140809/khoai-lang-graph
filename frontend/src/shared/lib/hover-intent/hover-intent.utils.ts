/**
 * Whether a pointer of this kind rests where the user looks, as a mouse does. A finger and a pen
 * touch and lift: they come and leave with a tap.
 */
export function isHoveringPointer(pointerType: string): boolean {
  return pointerType !== 'touch' && pointerType !== 'pen'
}
