'use client'

import { ChevronLeftIcon, ChevronRightIcon } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'
import { useWatch } from 'react-hook-form'

import type { Interrupt, InterruptOption } from '@/modules/review/entities'
import type { Run } from '@/modules/run/entities'
import { DirectionalSwap } from '@/shared/components/animation'
import { Button } from '@/shared/components/ui/button'
import { PendingButton } from '@/shared/components/ui/pending-button'
import { Questionnaire } from '@/shared/components/ui/questionnaire'

import { answerReviewMessages as words } from '../answer-review.constants'
import type { AnswerStep } from '../answer-review.types'
import { answerSteps, notedPointCount } from '../answer-review.utils'
import { useAnswerReviewForm } from '../hooks/useAnswerReviewForm'
import { useAnswerSteps } from '../hooks/useAnswerSteps'
import { type FeedbackBoxContextValue, FeedbackBoxProvider } from './FeedbackBoxContext'
import { OptionsColumn } from './options/OptionsColumn'
import { OpenPoints } from './points/OpenPoints'
import { QuestionField } from './QuestionField'

interface AnswerReviewFormProps {
  interrupt: Interrupt
  run: Run
}

/**
 * The answer to a review, one thing at a time: each of its questions on a step of its own, the
 * open points together on one, then its options in a column. An option that needs feedback carries
 * its box inside it, ready to write in as soon as it is chosen, and one send finishes the whole
 * answer. A step too tall for the screen scrolls inside the form.
 */
export function AnswerReviewForm({ interrupt, run }: AnswerReviewFormProps) {
  const { form, selectOption, clearNotes, send, sendOnKey, isPending, keys } = useAnswerReviewForm(
    interrupt,
    run,
  )
  const questions = interrupt.questions
  const steps = answerSteps(questions)
  const answers = useWatch({ control: form.control, name: 'answers' })
  const noted = notedPointCount(questions, answers)
  const hasOptions = interrupt.options.length > 0
  const stepCount = steps.length + (hasOptions ? 1 : 0)
  const { step, direction, goTo, form: formRef, focusStep } = useAnswerSteps(stepCount, send)
  const isLast = step === stepCount - 1
  const current = steps.at(step)
  const problem = problemElsewhere(form.formState.errors.answers, current)
  const stepNav = <StepNav step={step} stepCount={stepCount} onStep={goTo} />

  return (
    // Not a form of its own: each question is drawn in a form by the questionnaire, and a form
    // cannot hold a form. Enter and the button send the answer from here.
    <div ref={formRef} aria-keyshortcuts={keys} className="flex min-h-0 flex-col gap-2">
      {/* The open points are not asked by an agent, and their step says what it is. */}
      {hasOptions && questions.some(({ about }) => about === undefined) && (
        <p className="text-xs font-medium text-muted-foreground">{words.agentAsks}</p>
      )}
      {/* The step takes a share of the height of the screen at most, less where the place of the form
          leaves less, and scrolls past it, so that a long one leaves the send, and the page around
          the form, in sight. The swap clips what slides out of it, so the room that keeps the ring
          of a focus whole is inside the swap; a margin takes it back, and a focus that scrolls an
          answer into view keeps it too. */}
      <div
        data-slot="answer-step"
        className="-m-1 max-h-(--review-step-max-height) min-h-24 scroll-py-1 overflow-y-auto"
      >
        {/* The step that is shown slides out before the next one slides in from the side it comes from: forward from the right, back from the left. */}
        <DirectionalSwap
          swapKey={step}
          direction={direction}
          mode="wait"
          distance={0.08}
          duration={250}
          className="p-1"
        >
          <div ref={focusStep} className="flex flex-col gap-2">
            {current?.kind === 'question' && (
              <QuestionStep
                key={current.question.key}
                question={current.question}
                control={form.control}
                nav={stepNav}
              />
            )}
            {current?.kind === 'points' && (
              <OpenPoints questions={current.questions} control={form.control} nav={stepNav} />
            )}
            {current === undefined && (
              <OptionsStep
                options={interrupt.options}
                chosen={form.watch('option')}
                feedback={form.watch('feedback')}
                nav={stepCount > 1 ? stepNav : null}
                onSelect={selectOption}
                onFeedback={(text) => {
                  form.setValue('feedback', text)
                }}
                onFeedbackKey={sendOnKey}
                noted={noted}
                onClearNotes={clearNotes}
                isRefused={form.formState.errors.option != null}
              />
            )}
          </div>
        </DirectionalSwap>
      </div>
      {[form.formState.errors.option, form.formState.errors.feedback].map(
        (error) =>
          error?.message != null && (
            <p key={error.message} role="alert" className="text-xs text-destructive">
              {error.message}
            </p>
          ),
      )}
      {problem !== null && (
        <p role="alert" className="text-xs text-destructive">
          {words.incompleteElsewhere(problem)}
        </p>
      )}
      {isLast && (
        <div className="flex justify-end">
          <PendingButton
            type="button"
            pendingLabel={words.sending}
            pending={isPending}
            onClick={() => {
              void send()
            }}
          >
            {hasOptions ? words.send : words.sendAnswers}
          </PendingButton>
        </div>
      )}
    </div>
  )
}

/** The questions of a step; the step of the options has none. */
function questionsOf(step: AnswerStep | undefined): Interrupt['questions'] {
  if (step === undefined) return []
  return step.kind === 'question' ? [step.question] : step.questions
}

/** What is wrong with an answer of a step that is not shown, which would otherwise stop the send without a word; null when nothing is. */
function problemElsewhere(
  errors: Partial<Record<string, { message?: string | undefined }>> | undefined,
  current: AnswerStep | undefined,
): string | null {
  const shown = new Set(questionsOf(current).map(({ key }) => key))
  const hidden = Object.entries(errors ?? {}).find(([key]) => !shown.has(key))
  return hidden?.[1]?.message ?? null
}

/** A question of the answer on its step, with the steps to move on beside it. */
function QuestionStep({
  question,
  control,
  nav,
}: {
  question: Interrupt['questions'][number]
  control: ComponentProps<typeof QuestionField>['control']
  nav: ReactNode
}) {
  return (
    <Questionnaire>
      <QuestionField question={question} control={control} actions={nav} />
    </Questionnaire>
  )
}

/** The last step of the answer: its options in a column, with the box of feedback inside the one that is chosen. */
function OptionsStep({
  options,
  chosen,
  feedback,
  nav,
  onSelect,
  onFeedback,
  onFeedbackKey,
  noted,
  onClearNotes,
  isRefused,
}: {
  options: readonly InterruptOption[]
  chosen: string | null
  feedback: string
  /** The steps to move on; left out when the options are the only step. */
  nav: ReactNode
  onSelect: (option: InterruptOption) => void
  onFeedback: (text: string) => void
  onFeedbackKey: FeedbackBoxContextValue['onFeedbackKey']
  /** How many open points carry a note. */
  noted: number
  onClearNotes: () => void
  /** Whether the send of the option was refused, which the form says in its own words. */
  isRefused: boolean
}) {
  const isApproving = options.find(({ key }) => key === chosen)?.approves === true
  return (
    <>
      {nav !== null && <div className="flex justify-end">{nav}</div>}
      {noted > 0 && isApproving && (
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!isRefused && (
            <p className="min-w-0 flex-1 text-xs text-muted-foreground">{words.notesGo(noted)}</p>
          )}
          <Button type="button" variant="ghost" size="xs" onClick={onClearNotes}>
            {words.clearNotes}
          </Button>
        </div>
      )}
      <FeedbackBoxProvider value={{ feedback, onFeedback, onFeedbackKey }}>
        <OptionsColumn options={options} chosen={chosen} onSelect={onSelect} />
      </FeedbackBoxProvider>
    </>
  )
}

/** The steps of the answer: one back, the count, one forward. */
function StepNav({
  step,
  stepCount,
  onStep,
}: {
  step: number
  stepCount: number
  onStep: (step: number) => void
}) {
  return (
    <div className="flex shrink-0 items-center gap-1">
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        aria-label={words.previous}
        disabled={step === 0}
        onClick={() => {
          onStep(step - 1)
        }}
      >
        <ChevronLeftIcon aria-hidden />
      </Button>
      <p className="text-xs text-muted-foreground">{words.step(step + 1, stepCount)}</p>
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        aria-label={words.next}
        disabled={step === stepCount - 1}
        onClick={() => {
          onStep(step + 1)
        }}
      >
        <ChevronRightIcon aria-hidden />
      </Button>
    </div>
  )
}
