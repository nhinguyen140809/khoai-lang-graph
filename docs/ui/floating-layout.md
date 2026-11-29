# Floating Layout

The direction of the interface: a background that runs the full width of the window, and every other surface floating on it, rounded, bordered, with air between them. This page holds the findings behind the direction, the rules taken from them, the references behind the rules, and the plan of how the two views adopt it. The screens the direction decorates are in [Screen Skeletons](skeletons.md), and the apps behind the layout are in [UI Reference Apps](reference-apps.md).

What is written here is a direction, not a finished design. Only the first step of the plan (the radius of the floating surface) is done; every other step is planned and lands one phase at a time.

## Contents

- [Floating Layout](#floating-layout)
  - [Contents](#contents)
  - [1. What floating is](#1-what-floating-is)
  - [2. What the repo has](#2-what-the-repo-has)
  - [3. Rules](#3-rules)
  - [4. References](#4-references)
  - [5. Plan](#5-plan)
  - [6. The work area](#6-the-work-area)
  - [7. Open points](#7-open-points)

---

## 1. What floating is

A surface reads as floating on the background when four things hold. The first is the essence; the other three support it.

| Ingredient                                      | Role                                                                                                        | Where it comes from                                         |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Background visible around the surface           | The essence: a gap that shows the background turns a surface from a wall into an object placed on the frame | Layout spacing: padding of the shell, gaps between surfaces |
| Rounded corners                                 | An object, not a wall                                                                                       | `Surface` (`rounded-lg`), and the radius of its size        |
| Border and a tone different from the background | The figure parts from the ground                                                                            | `Surface` (`border bg-background`), theme tokens            |
| Shadow                                          | Lift; weak on the dark theme, where the border and the tone do the work                                     | `FloatingSurface` (`shadow-lg`)                             |

Blur is not one of the ingredients. It only adds when something colorful or moving sits behind the surface; with a calm, static background, opaque panels with visible gaps read as floating, at no rendering cost at all. The windows of macOS are the everyday proof: opaque, and floating on the wallpaper because the wallpaper shows around them.

The width of the gap is a dialect of its own. One to two pixels reads as a divider between sections of one surface, the hairline of an editor; eight pixels and more reads as objects placed on a surface. Both are floating, with a different character: the developer view takes the tight one, the user view the wide one (rule 2 below).

## 2. What the repo has

| What                                                                                                   | Where                                           | State                                                                                                                       |
| ------------------------------------------------------------------------------------------------------ | ----------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| `Surface`, a rounded bordered area on the background of the frame                                      | `src/shared/components/ui/surface.tsx`          | The base of every panel; opaque                                                                                             |
| `FloatingSurface`, which floats at a place of its area and takes a material (`glass`, `mist`, `frost`) | `src/shared/components/ui/floating-surface.tsx` | Its radius follows its size: `sm` md, `default` and `none` lg, `lg` xl; `FloatingStack` places several of them at one place |
| The radius scale, from one `--radius` token (0.375rem) at steps 0.6, 0.8, 1, 1.4, 1.8, 2.2 and 2.6     | `src/app/styles/tokens.css`                     | In place; `rounded-*` utilities resolve to it                                                                               |
| Radius caps on small controls, the `min(token, fraction of the height)` idiom                          | `button.tsx`, `node-status-indicator.tsx`       | In place (`rounded-[min(var(--radius-md),10px)]` and kin)                                                                   |
| Radius already scaled by size                                                                          | `attachment.tsx`                                | `default` and `sm` xl, `xs` lg                                                                                              |
| Two shells over one set of parts: `Workbench` for the developer view, `Desk` for the user view         | `src/shared/components/frame/`                  | The per-view split already lives at the composition level                                                                   |
| A gutter of the content column, on the right only                                                      | `Workbench.tsx` (`pr-1.5`)                      | The seed of the developer-view gutters                                                                                      |

Fixed radii that stay fixed on purpose: the chat `bubble` (a chat bubble keeps one radius whatever its length), and the rows of `item`, `questionnaire` and the flow `node` (near-fixed heights; one radius slot fits them all).

One finding to act on: in the dark theme `--sidebar` and `--background` are both `#011627`, so a panel on the frame separates today by border and radius alone, not by tone. The shared background of phase 1 is what makes the gaps speak in the dark theme; it is not decoration.

## 3. Rules

1. **No library migration.** Floating UI is a positioning engine (anchor, flip, shift), not a visual style; Radix, which the shadcn parts run on, already uses it for popper positioning. The components are owned copy; the look is theme and layout work.
2. **One design language, two densities.** Shared across views: color tokens, radius, borders, type, motion, and the background. Per view: density of content, width of the gutters, and the material of the surfaces. The developer view is compact with tight gutters and opaque panels; the user view is roomy with wide gutters and glass on its floating elements.
3. **Materials are named fills; values are tokens.** The `variant` of a component says its role (`default`, `popover`); its `material` prop says its fill (`glass`, `mist`, `frost`), whose tint and blur live in `tokens.css` as `--surface-<material>-*`, adopted through the `surface-*` utilities. No `glass-1`, `glass-2`, `glass-3`: a numbered variant is a tuning knob leaking into every call site. A component that always floats over content takes its material by its role (a popover is mist, a toast is frost); a component whose surface changes by place takes the `material` prop (the card); a component whose `variant` is the fill (the button, the badge) takes the materials among its fills.
4. **Radius follows the size scale.** The bigger a surface, the wider it rounds, and never wider than the radius token of its size. CSS cannot measure a surface's own box for a uniform radius (percentages distort per axis), so the scale is discrete, as in every system of the references below.
5. **Glass is a seasoning, with rules.**
   - Reading text sits on opaque surfaces: the panels of the developer view, and long text everywhere.
   - Glass belongs to thin standing elements (status bar, command palette, floating chips) and to the surfaces of the user view that float over the background.
   - No blur over moving or scrolling content (the message feed, trace trees, the workflow graph, face animation): the backdrop re-blurs every frame, and the cost also grows with the area of the blur and its radius.
   - No accent-colored text and no hyperlinks over glass: both fail contrast at small sizes.
   - The tooltip keeps its inverted solid fill: its contrast is its own, whatever floats behind
     it, and no filter runs for it.
   - The state of an item takes its opacity from what it floats on: a translucent veil on a bar
     with no fill of its own, a solid fill on a surface of a material or of the page.
   - No two glass panes edge to edge: the seam between two blurs shows.
   - Alpha and blur pair; the darker the tint, the less the blur is seen, and the less it is needed: `/40` to `/60` takes a wide blur (16 to 24px), `/60` to `/80` a small one (8 to 12px), `/85` and above needs no blur.
   - The fallback chain ends at solid: `supports-backdrop-filter` (already on the glass variant), and `prefers-reduced-transparency`, which the tokens answer by taking the page.

## 4. References

| Reference                                                                                          | What it gave                                                                                                                                                                                     |
| -------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [Apple HIG, Materials](https://developer.apple.com/design/human-interface-guidelines/materials)    | Materials named by role (sidebar, header, popover, menu, tooltip, sheet) at thickness levels; vibrancy, label text that adapts to a material                                                     |
| [Microsoft Fluent 2, Acrylic](https://learn.microsoft.com/en-us/windows/apps/design/style/acrylic) | The recipe (background, blur, exclusion blend, tint, noise); background vs in-app acrylic; transient surfaces get the blur, vertical panes stay opaque; the fallback chain; the legibility notes |
| [Microsoft Fluent 2, Mica](https://learn.microsoft.com/en-us/windows/apps/design/style/mica)       | The cheap base layer: the wallpaper is sampled once, with no cost per frame; the model for the full-width background                                                                             |
| [Material 3, Shape scale](https://m3.material.io/styles/shape)                                     | Radius tokens assigned by the category and size of a component, not by pixel measurement                                                                                                         |
| [Tailwind CSS, Backdrop filter](https://tailwindcss.com/docs/backdrop-filter)                      | The utility layer for blur and saturate                                                                                                                                                          |

## 5. Plan

A floating specimen carries its own background, for the background is half of what it shows: `FloatingSurfaceCard` in the showcase already does this with its `FloatingArea`, whose sample text is there, as its comment says, so the glass has something to blur. Design systems elsewhere show a material the same way: Storybook gives every story a backdrop of its own, Apple photographs its materials over vivid images, Fluent shows acrylic over a wallpaper, and Material 3 renders its surfaces on colored canvases. The bench of phase 1 follows that pattern; a full page of the showcase as the environment waits for the real background of phase 2, when the page itself sits on it and every card enjoys it.

| Phase                           | Work                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     | Lands in                                                |
| ------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| 0, done                         | The radius of the floating surface follows its size; the tests assert it                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 | `floating-surface.tsx`, its test data                   |
| 1, bench                        | A "Floating layout" card in the design-system showcase: a canvas that carries its own candidate backgrounds (the fills stay local to the card until one is chosen), holding the vocabulary of the direction: `Surface` panels with gutters between them and the edges of the canvas, the kinds of a surface (`default`, `popover`, `glass`), the glass materials (`glass`, `mist`, `frost`) as big cards on the picture, a `Card` in every fill, and a floating surface in glass; grouped by tight and wide gutters and glass on and off, in the theme that the switch of the page shows | A new card of the design-system showcase                |
| 2, background                   | A background layer, fixed, the full width of the window, behind both views, a tone away from the panel fills in both themes; this is what makes the gaps speak in the dark theme                                                                                                                                                                                                                                                                                                                                                                                                         | The app layout, `styles/tokens.css`                     |
| 3, user view                    | The playground of the user view on the shared `Surface` and `FloatingSurface`: wide gutters, gaps between surfaces, glass on the floating elements; checked in both themes                                                                                                                                                                                                                                                                                                                                                                                                               | The desk frames (`StudioFrame`, `LibraryFrame`)         |
| 4, developer view joins         | Padding on all sides of the content of the workbench (today `pr-1.5` on the right only), gaps between the workspace surfaces, panels opaque, bars docked                                                                                                                                                                                                                                                                                                                                                                                                                                 | `Workbench.tsx`, `TabbedWorkspace`, `UntabbedWorkspace` |
| 5, frost on thin bars, optional | The status bar takes a light frost, a small blur radius, over the static background only; the popovers, the menus, the palette and the toast already carry their materials by their role                                                                                                                                                                                                                                                                                                                                                                                                 | `StatusBar`                                             |
| 6, tokens per view, when needed | The glass materials already read their tint and blur from the `--surface-<material>-*` tokens of `tokens.css`; what remains is to scope those tokens by a `data-view` attribute at the root of each view, when the two views need different values                                                                                                                                                                                                                                                                                                                                       | `tokens.css`, the layout of each view                   |

The phases land in order, and each one is useful on its own: the bench of phase 1 tunes the values that phases 2 and 3 adopt, and after phase 4 the two views read as one product.

## 6. The work area

The first piece of phase 3, landed: the main region of the user view over the background of the app, as the chat of a project shows it. Its parts:

| Part                | What it is                                                                                                                                                                 |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The island          | The messages of the chat in a `frost` island of their own, `m-2` inside the region; it opens out of the button under the prompt and goes back into it (`Zoom`)             |
| The floating prompt | The prompt of the chat at the bottom center of the region, in a strip that passes the pointer on outside the prompt; what waits above it (a pending review) floats with it |
| The stack           | A `FloatingStack` at the top left, under the bar of the desk: the `RunStatusCard` above, the `AgentRail` under it                                                          |
| The mode            | `chat` or `playground`, named by the query of the page (`?work=playground`), read through `useWorkMode`; the button under the prompt turns it over                         |

The name answers "what is this region": it is where the work of the project happens, whichever mode it is in. The config answers "how do the parts learn the mode": the address of the page names it, as it names what the reader shows, so a reload or a shared link keeps the mode and Back leaves the playground; every part reads the same address through `useWorkMode`, with no provider to place and no store to own the state. Opening the playground adds a step to the history, as opening the reader does; coming back replaces the address.

Rules of the area:

- The stack is always mounted; the area reads its layout once (`useWorkAreaLayout`) and tells the parts. With room around it, which the playground alone gives, the status card is held open (`isPinned`) and the rail of the agents shows; with the reader beside, or in the chat, the card is closed and the rail leaves. The rail of the tools at the other edge stays as close to the edge as the bar of the desk, in both modes.
- The status card is the bar of stages, moved from under the prompt, with the stage the run is at under it, in the color of its status. A pointer or a focus on the card opens it as the room does: it widens (`w-52` to `w-72`) and the status comes in words under the stage; closed, the words stay for assistive technology. No per-segment tooltip here: the line says what the run is at.
- The rail lists every agent of the two workflows (requirements first, the assistance that answers a message about the app after a line) and marks the one at work now; a review stage has no agent of its own, so the agent of the stage before it, whose work is under review, stands in. In a window too low for it the rail shrinks, down to 60% of its size, and past that it scrolls, with no scroll bar and with the faces still leaning out over its edge.
- The menu of an agent opens after a mouse rests on its face (300ms), stays while the pointer is on it, and closes a moment after the pointer has left (300ms); a click or a tap opens it at once. It holds the model and the effort, each opening its values beside it, and a choice applies at once. The model is one of the catalog that serves the role, saved as the model setting of that agent role, and the menu says so while the models load or when they cannot; the effort is a sketch that the rail keeps, for no endpoint takes it yet.
- The prompt floats over the island, so the scroller of the messages leaves it room to be read (`pb-28` at its end).
- The chat island opens out of the button under the prompt, the way a window of macOS opens out of its icon in the dock, and goes back into it as the playground takes its place: `Zoom` in the animation folder measures the way between the island and the button and plays it as a scale and a slide, over the time and curve of a panel that resizes. The playground needs no island of its own: it sits on the background of the app directly.
- Whatever the playground holds stays in the page behind a translucent island, so the glass has something to show, but its animations stop while the chat covers it: a blur over moving content re-blurs every frame (rule 5). A solid island may drop it from the page instead. What goes off the screen rests on its own: `useIsInView` of `shared/lib/viewport`, as the faces already use it.
- The rails of the work area and of the desk magnify their items under the pointer, the way the dock of macOS magnifies its icons: `Fisheye` in the animation folder scales each item that says `data-fisheye-item` by the nearness of the pointer along the rail, on a cosine that makes the items rise and fall as one wave. The items keep their places, so the rail keeps its shape and its length; nothing grows when the user asked for less motion.
- The code lives inside the chat widget of the activity module, for a widget never imports another widget: the user view places `UserActivityChat`, which lays the chat out in the work area, and the developer view places `ActivityChat`, which knows nothing of it; both take their parts from `ChatThread`. The parts of the area sit under `widgets/chat/components/work-area/`, and the save of the model of an agent is the `choose-model` feature of the `llm-model` module.

## 7. Open points

- Whether the bars of the developer view float as islands (the canvas look) or stay docked (the app-window look); phase 4 keeps them docked.
- The tone of the shared background in the dark theme, where it must part from `--background` (`#011627`) for the gaps to read.
- The exact alpha and blur values of the glass of each view, to be tuned on the bench of phase 1 and in the playground of phase 3.
- Whether the developer view ever takes glass beyond the thin bars of phase 5.
- What the playground itself shows on the stage of the area (the agent faces are the plan) once the island has gone back into the button; the mascot of the 404 is a cousin of it.
- The effort of an agent: the rail keeps it, for no endpoint takes it. Whether an effort is offered per model, per provider, or not at all is not decided (the catalog says nothing about it), and whether the settings take a temperature from the card is open too.
