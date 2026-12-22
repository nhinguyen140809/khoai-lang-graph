"""The words of the errors this feature answers with: the `detail` of an error, or the message
of a field problem."""

SESSION_NOT_FOUND = "The session does not exist."
MONTH_INVALID = "The month is not YYYY-MM."
PASSWORD_WRONG = "The password is wrong."  # noqa: S105 - the words of an error
PASSWORD_UNCHANGED = "Use a password that differs from the current one."  # noqa: S105 - the words of an error
SIGN_IN_FAILED = "The email or the password is wrong."
EMAIL_TAKEN = "An account with this email exists."
PASSWORD_TOO_SHORT = "Use at least {length} characters."  # noqa: S105 - the words of an error
SETTING_IS_NULL = "Give a value, or leave the field out."
