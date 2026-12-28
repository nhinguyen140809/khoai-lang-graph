<!-- What the model reads when it asks the user in the same message as other calls. -->

Your question was not asked, because a call of `ask_user` must be the only call of its message: the answer runs your step again, and the other calls of the message would run a second time. Make the other calls first. Then, if you still need the answer, call `ask_user` alone in a message of its own.
