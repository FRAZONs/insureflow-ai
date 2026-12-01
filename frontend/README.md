
## Design system and motion

Dark "midnight" theme with glass surfaces, aurora glows and a canvas particle backdrop (`src/components/fx`). Tokens live in `tailwind.config.js` (`ink`, `fg`, `accent`, `gold`); shared classes (`.card`, `.input`, `.btn-*`, `.table`) are in `src/index.css`. Page transitions, staggered lists and animated counters are in `src/components/fx/motion.tsx`. Motion is disabled for users with `prefers-reduced-motion`.

### Added dependencies (one-line justifications)

- `framer-motion`: route transitions, shared-layout nav pill and staggered entrances without hand-rolled animation code.
- `@fontsource-variable/inter`, `@fontsource-variable/fraunces`: self-hosted fonts, so the gateway's strict CSP (`default-src 'self'`) needs no external font host.
