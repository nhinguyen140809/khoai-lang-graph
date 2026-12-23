"""The words of the errors that the documents answer with: the `detail` of an error, or the message
of a field problem."""

DOCUMENT_NOT_FOUND = "The document does not exist."
UPLOAD_TOO_LARGE = "Uploads are at most {limit}."
VERSION_NOT_FOUND = "Version {version} does not exist."
TEXT_READ_ALREADY = "The text of this version has been read already."
FORMAT_UNSUPPORTED = "'{extension}' is not one of {formats}."
FORMAT_NOT_RECOGNIZED = "The file is not a {format} file."
VERSION_FORMAT_DIFFERS = "A new version of this document is a {format} file."
FILE_UNREADABLE = "The {format} file could not be read."
