export type { AgentFaceProps, FaceStyleKey, MoodOverride } from './agent/agent-face.types'
export { faceStyleKeys } from './agent/agent-face.types'
export { unsetStates } from './agent/agent-mood.constants'
export { plainEyeMotions } from './agent/agent-motion.constants'
export { AgentFace } from './agent/AgentFace'
export { FaceName } from './agent/FaceName'
export { FaceRulesProvider } from './agent/FaceRulesProvider'
export { FaceStyleProvider } from './agent/FaceStyleProvider'
export { useFaceRules } from './agent/hooks/useFaceRules'
export { defaultFaceRules } from './agent/look/face-look.constants'
export type {
  BlobLayout,
  BlobShape,
  EyeGap,
  FaceLook,
  FaceRules,
  FaceShape,
  Range,
} from './agent/look/face-look.types'
export { blobShapes, eyeGaps, faceShapes } from './agent/look/face-look.types'
export { faceOf } from './agent/look/face-look.utils'
export type { FaceDrive, FaceMotions, FaceProps, FaceState, Mood } from './face.types'
export { moods } from './face.types'
export { faceSpecOf, randomOf, randomSpec } from './human/catalog/spec.utils'
export { spotOf } from './human/eyes/eye.utils'
export { faceCatalog } from './human/human-face.constants'
export type {
  FaceCatalog,
  FacePart,
  FacePartFamily,
  FaceSpec,
  FaceTags,
  HumanFaceProps,
  HumanFrame,
} from './human/human-face.types'
export { HumanFace } from './human/HumanFace'
export { moodOfState } from './mood/face-mood.utils'
export { faceMotionKinds } from './motion/face-motion.constants'
export { PersonAvatar, type PersonAvatarSize } from './PersonAvatar'
