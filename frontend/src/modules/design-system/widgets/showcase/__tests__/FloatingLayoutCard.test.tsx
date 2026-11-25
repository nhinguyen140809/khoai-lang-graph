import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { expectText } from '@/test/steps'

import { FloatingLayoutCard } from '../components/cards/layers/FloatingLayoutCard'

describe('FloatingLayoutCard', () => {
  it('names every candidate background of the bench', async () => {
    renderWithProviders(<FloatingLayoutCard />)

    for (const name of ['one blue glow', 'two blue glows', 'blue and yellow', 'wallpaper']) {
      await expectText(name)
    }
  })

  it('shows the kinds of a surface, the glass materials and the card in every fill', async () => {
    renderWithProviders(<FloatingLayoutCard />)

    await expectText('popover')
    // `default` names a kind of surface and a fill of the card, `glass` a kind, a material and a
    // fill, and `mist` and `frost` a material and a fill.
    expect(await screen.findAllByText('default')).toHaveLength(2)
    expect(await screen.findAllByText('glass')).toHaveLength(3)
    expect(await screen.findAllByText('mist')).toHaveLength(2)
    expect(await screen.findAllByText('frost')).toHaveLength(2)
    await expectText('45% of the page in light, 60% in dark, 16px of blur')
  })

  it('shows the two views: the opaque bar of the developer, the glass bar of the user', async () => {
    renderWithProviders(<FloatingLayoutCard />)

    await expectText('khoai / mentor platform')
    // The developer view holds one opaque bar; the user view is drawn once, over the picture,
    // and its glass bar holds both buttons.
    expect(await screen.findAllByText('Copy')).toHaveLength(2)
    expect(await screen.findAllByText('Read aloud')).toHaveLength(1)
  })
})
