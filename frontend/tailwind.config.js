/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        surface: {
          950: '#0b0c0e',
          900: '#111317',
          850: '#16191f',
          800: '#1d2129',
          700: '#272b35',
        },
        accent: {
          cyan: '#38bdf8',
          amber: '#eab308',
          emerald: '#22c55e',
          rose: '#ef4444',
          violet: '#a78bfa',
        },
      },
    },
  },
  plugins: [],
};
