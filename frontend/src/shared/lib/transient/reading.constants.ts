/** The room to come to a text before the reading of it begins, in milliseconds. */
export const readingSettleMs = 3500

/** The time of each word of a text, at a pace that reads slower than the average reader, in milliseconds. */
export const readingPerWordMs = 400

/** The longest a text stays however long it grows, in milliseconds, for the chat holds the whole of it. */
export const readingMostMs = 30000

/**
 * How long what has been read stays after the pointer has left it or the focus has gone out of
 * it, so that a last look back still finds it: the least time a hold lets go into.
 */
export const readDepartMs = 2000
