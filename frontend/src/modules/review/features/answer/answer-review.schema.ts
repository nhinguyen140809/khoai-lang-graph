import { z } from 'zod'

import type { InterruptQuestion } from '@/modules/review/entities'
import { questionAnswerSchema } from '@/modules/workflow/entities'
import { isBlank } from '@/shared/lib/guards'

import { answerReviewMessages } from './answer-review.constants'
import type { AnswerProblem } from './answer-review.types'
import { answerProblem, notedPointCount } from './answer-review.utils'

/** The words of a problem of an answer, by its type. */
function problemWords(problem: AnswerProblem): string {
  const words = answerReviewMessages.problems[problem.type]
  return words(problem as never)
}

/** The schema of the form that answers a review: the option, the feedback and the answers. */
export function answerReviewFormSchema(interrupt: {
  options: { key: string | null; requires_feedback: boolean; approves: boolean }[]
  questions: InterruptQuestion[]
}) {
  return z
    .object({
      option: z
        .string()
        .nullable()
        .refine((option) => option !== null || interrupt.options.length === 0, {
          message: answerReviewMessages.chooseOption,
        }),
      feedback: z.string(),
      answers: z.record(z.string(), questionAnswerSchema),
    })
    .superRefine((values, context) => {
      const chosen = interrupt.options.find(({ key }) => key === values.option)
      const noted = notedPointCount(interrupt.questions, values.answers)
      // An approval sends nothing back, so notes written beside it would be lost.
      if (chosen?.approves === true && noted > 0) {
        context.addIssue({
          code: 'custom',
          path: ['option'],
          message: answerReviewMessages.notesNotSent(noted),
        })
      }
      // Notes on open points are feedback too.
      if (chosen?.requires_feedback === true && isBlank(values.feedback) && noted === 0) {
        context.addIssue({
          code: 'custom',
          path: ['feedback'],
          message: answerReviewMessages.writeFeedback,
        })
      }
      for (const question of interrupt.questions) {
        const problem = answerProblem(question, values.answers[question.key])
        if (problem !== null) {
          context.addIssue({
            code: 'custom',
            path: ['answers', question.key],
            message: problemWords(problem),
          })
        }
      }
    })
}
