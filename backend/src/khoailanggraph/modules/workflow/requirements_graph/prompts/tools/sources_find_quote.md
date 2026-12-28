<!-- The description of the tool that checks that some words are in a research document word for word. -->

Check whether some words are in a research document one after another, before you write them as a quote. Upper and lower case count the same, and so do a space and a line break. The answer is a JSON object: with `verbatim` true, `quote` holds the words as the document writes them, so copy that; with `verbatim` false, `nearest` holds the sentence of the document that is most like the words, so quote that sentence exactly or choose other words.
