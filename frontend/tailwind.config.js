/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Midnight surfaces.
        ink: { 950: '#05070f', 900: '#0a0e1a', 800: '#0f1424', 700: '#171d33' },
        // Foreground scale: text-fg (primary) down to text-fg-faint (hints).
        fg: { DEFAULT: '#eef1fb', soft: '#c9d0e8', muted: '#94a0c0', faint: '#5d6788' },
        accent: { DEFAULT: '#a5b4fc', strong: '#818cf8' },
        gold: { DEFAULT: '#e8c872', soft: '#f3e2b0' },
        brand: { 50: '#eef2ff', 100: '#e0e7ff', 500: '#6366f1', 600: '#5457e8', 700: '#4338ca' },
      },
      fontFamily: {
        sans: ['"Inter Variable"', 'ui-sans-serif', 'system-ui', 'Segoe UI', 'sans-serif'],
        display: ['"Fraunces Variable"', 'Georgia', 'ui-serif', 'serif'],
      },
      boxShadow: {
        glow: '0 0 0 1px rgba(129,140,248,.35), 0 10px 32px -10px rgba(99,102,241,.65)',
        'glow-lg': '0 0 0 1px rgba(129,140,248,.4), 0 18px 60px -12px rgba(99,102,241,.7)',
        glass: 'inset 0 1px 0 rgba(255,255,255,.07), 0 24px 60px -24px rgba(0,0,0,.65)',
      },
      keyframes: {
        float: { '0%,100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-10px)' } },
        shimmer: { '100%': { transform: 'translateX(100%)' } },
        'drift-a': {
          '0%,100%': { transform: 'translate3d(0,0,0) scale(1)' },
          '50%': { transform: 'translate3d(8%,6%,0) scale(1.15)' },
        },
        'drift-b': {
          '0%,100%': { transform: 'translate3d(0,0,0) scale(1.1)' },
          '50%': { transform: 'translate3d(-9%,-5%,0) scale(.95)' },
        },
        'pan-gradient': { '0%,100%': { backgroundPosition: '0% 50%' }, '50%': { backgroundPosition: '100% 50%' } },
        'ping-soft': { '0%': { transform: 'scale(1)', opacity: '.7' }, '80%,100%': { transform: 'scale(2.4)', opacity: '0' } },
      },
      animation: {
        float: 'float 7s ease-in-out infinite',
        'float-slow': 'float 11s ease-in-out infinite',
        shimmer: 'shimmer 1.6s infinite',
        'drift-a': 'drift-a 22s ease-in-out infinite',
        'drift-b': 'drift-b 28s ease-in-out infinite',
        'pan-gradient': 'pan-gradient 8s ease infinite',
        'ping-soft': 'ping-soft 2s cubic-bezier(0,0,.2,1) infinite',
      },
    },
  },
  plugins: [],
};
