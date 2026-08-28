export default defineAppConfig({
  ui: {
    colors: {
      // Ink is the only "brand" colour: Nuxt UI's primary renders in greys.
      primary: 'ink',
      neutral: 'ink'
    },
    button: {
      defaultVariants: { size: 'md' }
    },
    tooltip: {
      slots: {
        // Nuxt UI ships the tooltip as a single line: `h-6` on the panel and
        // `truncate` on the text. That is right for "Open on GitHub" and wrong
        // for everything this site puts in a tooltip, which is a citation --
        // study, measured title, scale. The panel stayed 24px tall while the
        // content was 56px, so two of the three lines rendered outside the box,
        // over the card next to it. Every rating tooltip on the site was
        // affected, which means the mechanism that makes "we do not judge, the
        // study does" checkable was the broken one.
        content: 'h-auto max-w-xs items-start whitespace-normal py-1.5',
        text: 'whitespace-normal'
      }
    }
  }
})
