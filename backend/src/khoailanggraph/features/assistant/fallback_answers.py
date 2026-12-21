"""The words that the app gives for an answer when the model gave none, and how it asks for them."""

from __future__ import annotations

from khoailanggraph.features.assistant.schemas import DecisionKind

# By the kind of the decision and the language of the project. They stand in only after the model
# was asked again: a refusal should give its own reason.
FALLBACK_ANSWERS = {
    DecisionKind.GENERAL: {
        "en": "I could not put an answer together. Please ask again, or ask in another way.",
        "vi": "Mình chưa soạn được câu trả lời. Bạn hãy hỏi lại hoặc hỏi theo cách khác.",
    },
    DecisionKind.OUT_OF_SCOPE: {
        "en": "The app does not do this. It writes the requirements of a software product.",
        "vi": "Ứng dụng không làm việc này. Ứng dụng viết yêu cầu cho sản phẩm phần mềm.",
    },
}

# What the model reads when its answer holds no words.
ASK_FOR_WORDS = (
    "Your answer of kind `{kind}` has an empty `text`, so the user would read nothing. Return the "
    "same decision with the sentences for the user in `text`. For `out_of_scope`, say what the app "
    "does not do, why the request falls under it, and the closest thing that the app does."
)
