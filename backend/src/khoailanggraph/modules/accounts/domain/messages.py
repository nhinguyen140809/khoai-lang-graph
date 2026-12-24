"""The words of the errors that the accounts answer with: the `detail` of an error, or the message
of a field problem."""

SESSION_NOT_FOUND = "The session does not exist."
USER_NOT_FOUND = "The account does not exist."
PASSWORD_WRONG = "The password is wrong."  # noqa: S105 - the words of an error
PASSWORD_UNCHANGED = "Use a password that differs from the current one."  # noqa: S105 - the words of an error
SIGN_IN_FAILED = "The email or the password is wrong."
EMAIL_TAKEN = "An account with this email exists."
PASSWORD_TOO_SHORT = "Use at least {length} characters."  # noqa: S105 - the words of an error
SETTING_IS_NULL = "Give a value, or leave the field out."
NOT_A_ROLE = "Not an agent role."
GIVEN_TWICE = "Given more than once."
TEMPERATURE_OUT_OF_RANGE = "From {lowest:g} to {highest:g}."
DISPLAY_NAME_EMPTY = "Enter a name."
TEXT_TOO_LONG = "Use at most {length} characters."
AVATAR_URL_NOT_WEB = "Give an http or https address."
