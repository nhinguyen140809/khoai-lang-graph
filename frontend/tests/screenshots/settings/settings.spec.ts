import { userViewUrl } from '../../shared/backend-env.constants'
import { screenshots } from '../screenshot.utils'

screenshots('Settings', (shot) => {
  shot.at('Settings', '/settings')
  shot.at('Settings in the user view', `${userViewUrl}/settings`, { fullPage: true })
})
