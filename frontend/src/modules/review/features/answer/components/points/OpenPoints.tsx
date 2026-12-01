'use client'

import type { ReactNode } from 'react'
import { type Control, useController } from 'react-hook-form'

import type { InterruptQuestion, OpenPoint } from '@/modules/review/entities'
import { useValueLabelOf, valueTone } from '@/modules/workflow/entities'
import { Badge } from '@/shared/components/ui/badge'
import { Button } from '@/shared/components/ui/button'
import { Questionnaire } from '@/shared/components/ui/questionnaire'

import { answerReviewMessages as words } from '../../answer-review.constants'
import type { AnswerReviewFormValues } from '../../answer-review.types'
import { emptyAnswer, isAnswered } from '../../answer-review.utils'
import { QuestionField } from '../QuestionField'

type AnswerControl = Control<AnswerReviewFormValues, unknown, AnswerReviewFormValues>

/** The field whose labels and tones say how much a point weighs. */
const severityField = { path: 'validation_issue.severity', valueList: null }

/** The open points of a review in one list, each with its own answer, which may be left empty. */
export function OpenPoints({
  questions,
  control,
  nav,
}: {
  questions: readonly InterruptQuestion[]
  control: AnswerControl
  /** The steps to move on, beside the title of the list. */
  nav: ReactNode
}) {
  return (
    <div data-slot="open-points" className="flex flex-col gap-2">
      <div className="flex min-w-0 flex-wrap items-start justify-between gap-x-3">
        <p className="min-w-0 flex-1 font-heading text-base leading-snug font-semibold">
          {words.openPoints(questions.length)}
        </p>
        {nav}
      </div>
      <p className="text-sm text-muted-foreground">{words.openPointsHint}</p>
      <ul className="flex flex-col gap-2">
        {questions.map((question) =>
          question.about === undefined ? null : (
            <li key={question.key} className="rounded-lg border p-2">
              <OpenPointAnswer question={question} point={question.about} control={control} />
            </li>
          ),
        )}
      </ul>
    </div>
  )
}

/** One open point: how much it weighs, where it is, what is wrong, and the answer about it. */
function OpenPointAnswer({
  question,
  point,
  control,
}: {
  question: InterruptQuestion
  point: OpenPoint
  control: AnswerControl
}) {
  const {
    field: { value: answer, onChange },
  } = useController({ control, name: `answers.${question.key}` })
  const labelOf = useValueLabelOf(severityField, undefined)

  return (
    <Questionnaire>
      <QuestionField
        question={withWholeSuggestion(question, point)}
        control={control}
        title={point.title}
        actions={
          isAnswered(answer) ? (
            <Button
              type="button"
              variant="ghost"
              size="xs"
              aria-label={words.clearPointOf(point.title)}
              onClick={() => {
                onChange(emptyAnswer)
              }}
            >
              {words.clearPoint}
            </Button>
          ) : null
        }
        details={
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-1.5">
              {point.severity !== null && (
                <Badge variant="soft" color={valueTone(severityField.path, point.severity)}>
                  {labelOf(point.severity)}
                </Badge>
              )}
              <span className="text-xs text-muted-foreground">
                {[point.key, ...point.items].join(' · ')}
              </span>
            </div>
            <p className="text-sm whitespace-pre-line text-muted-foreground">{point.description}</p>
          </div>
        }
      />
    </Questionnaire>
  )
}

/** The question with the whole suggestion under the choice that follows it, which the server cuts short. */
function withWholeSuggestion(question: InterruptQuestion, point: OpenPoint): InterruptQuestion {
  const { suggestion } = point
  if (suggestion === null) return question
  return {
    ...question,
    choices: question.choices.map((choice) =>
      choice.key === 'suggested' ? { ...choice, description: suggestion } : choice,
    ),
  }
}
