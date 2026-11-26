import { screen } from '@testing-library/react'
import { FilesIcon } from 'lucide-react'
import { useMemo } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '@/test/render'
import { expectNoRole, expectRole, hoverOver, press } from '@/test/steps'

import { useDeskRailInset } from '../../hooks/useDeskRailInset'
import { useDeskTool } from '../../hooks/useDeskTool'
import { DeskRail } from '../DeskRail'
import { DeskToolsInBar } from '../DeskToolsInBar'

/** Offers a tool, as a page does, and renders nothing in place. */
function Offer({ isActive = false, onSelect = () => undefined }) {
  const icon = useMemo(() => <FilesIcon aria-hidden />, [])
  useDeskTool({ id: 'documents', label: 'Documents', icon, isActive, onSelect })
  return null
}

/** Asks the rail to sit in from the edge, as a page does, and renders nothing in place. */
function DrawnIn() {
  useDeskRailInset('sm')
  return null
}

describe('DeskRail', () => {
  it('sits flush with the edge, and in from it while the page asks', async () => {
    const page = (isDrawnIn: boolean) => (
      <>
        <Offer />
        {isDrawnIn && <DrawnIn />}
        <DeskRail />
      </>
    )
    const { rerender } = renderWithProviders(page(false))
    const rail = () => screen.getByRole('navigation', { name: 'Project tools' })
    await expectRole('navigation', 'Project tools')
    expect(rail()).toHaveAttribute('data-inset', 'none')

    // The rail moves among the children as the one that asks comes and goes, so it is read anew.
    rerender(page(true))
    expect(rail()).toHaveAttribute('data-inset', 'sm')

    rerender(page(false))
    expect(rail()).toHaveAttribute('data-inset', 'none')
  })

  it('shows each tool as a button in a rail, and none while no page offers one', async () => {
    const { rerender } = renderWithProviders(<DeskRail />)
    expectNoRole('navigation', 'Project tools')

    rerender(
      <>
        <Offer />
        <DeskRail />
      </>,
    )

    await expectRole('button', 'Documents')
    await expectRole('navigation', 'Project tools')
  })

  it('names the tool in a tooltip, which the icon alone does not say', async () => {
    renderWithProviders(
      <>
        <Offer />
        <DeskRail />
      </>,
    )

    await hoverOver(await screen.findByRole('button', { name: 'Documents' }))

    expect(await screen.findByRole('tooltip')).toHaveTextContent('Documents')
  })

  it('shows the tool as pressed while it is open, and selects it when pressed', async () => {
    const onSelect = vi.fn()
    renderWithProviders(
      <>
        <Offer isActive onSelect={onSelect} />
        <DeskRail />
      </>,
    )

    const button = await screen.findByRole('button', { name: 'Documents' })
    expect(button).toHaveAttribute('aria-pressed', 'true')
    await press(button)

    expect(onSelect).toHaveBeenCalledOnce()
  })
})

describe('DeskToolsInBar', () => {
  it('has no tool to show while no page offers one', () => {
    renderWithProviders(<DeskToolsInBar />)

    expectNoRole('button')
  })
})
