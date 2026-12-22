import type { Run, RunState, RunStep } from '@/modules/run/entities'

import { artifactRefOf } from '../../artifacts/artifact-refs.utils'
import { allArtifacts, allItems } from '../../artifacts/artifacts.lookup'
import { workflowDefinitionFixture } from '../../workflow/workflow.fixtures'

// The workflow state of a run, as the checkpoint of a step would hold it: the control of the run
// and references to the artifacts of the project, each present once the run reached its stage.
// The state lists no items: a step reads them from the project when it runs.

const stageKeys = workflowDefinitionFixture.stages.map(({ key }) => key)

interface Moment {
  stage: string
  status: string
  iteration: number
}

function valuesOf(projectId: string, { stage, status, iteration }: Moment) {
  const isReached = (from: string) => stageKeys.indexOf(stage) >= stageKeys.indexOf(from)
  const artifacts = allArtifacts().filter((artifact) => artifact.project_id === projectId)
  const latest = (kind: string) => {
    const found = artifacts.find((artifact) => artifact.kind === kind)
    return found === undefined ? null : artifactRefOf(found)
  }
  const personas = allItems().filter(
    (item) => item.project_id === projectId && item.kind === 'persona',
  )
  return {
    project_id: projectId,
    current_stage: stage,
    status,
    error: null,
    iteration_count: iteration,
    heard_personas: isReached('interviewing') ? personas.slice(0, 1).map(({ key }) => key) : [],
    interview_turn: isReached('interviewing') ? 3 : 0,
    interviewer_stop: false,
    elicitation_plan: isReached('planning') ? latest('elicitation_plan') : null,
    interview_transcripts: isReached('interviewing')
      ? artifacts.filter(({ kind }) => kind === 'interview_transcript').map(artifactRefOf)
      : [],
    validation_report: isReached('validation') ? latest('validation_report') : null,
    rework_directives: [],
  }
}

/** The workflow state of a run now, after its last step; the step is none for a run without steps. */
export function currentStateOfRun(run: Run, lastStep: RunStep | undefined): RunState {
  return {
    run_id: run.id,
    step_id: lastStep?.id ?? null,
    workflow_version: run.workflow_version,
    values: valuesOf(run.project_id, {
      stage: run.current_stage,
      status: run.status,
      iteration: run.iteration_count,
    }),
  }
}

/** The workflow state of a run after one of its steps. */
export function stateOfRunAfterStep(run: Run, step: RunStep): RunState {
  return {
    run_id: run.id,
    step_id: step.id,
    workflow_version: run.workflow_version,
    values: valuesOf(run.project_id, {
      stage: step.stage,
      status: step.status,
      iteration: step.iteration,
    }),
  }
}
