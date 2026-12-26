"""The words that the app gives for a reply when the model gave none."""

from __future__ import annotations

from khoailanggraph.modules.assistant.domain.decisions import DecisionKind

# By the kind of the decision and the language of the project. They stand in only after the model
# was asked again: a refusal should give its own reason.
FALLBACK_REPLIES = {
    DecisionKind.GENERAL: {
        "en": "I could not put an answer together. Please ask again, or ask in another way.",
        "vi": "Mình chưa soạn được câu trả lời. Bạn hãy hỏi lại hoặc hỏi theo cách khác.",
    },
    DecisionKind.OUT_OF_SCOPE: {
        "en": "The app does not do this. It writes the requirements of a software product.",
        "vi": "Ứng dụng không làm việc này. Ứng dụng viết yêu cầu cho sản phẩm phần mềm.",
    },
}
