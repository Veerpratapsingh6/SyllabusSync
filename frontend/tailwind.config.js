/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        // SyllabusSync Light Theme Design System (White & Black Minimalistic SaaS)
        obsidian: '#FFFFFF', // Main page background
        surface: '#F7F7F7', // Secondary background
        card: '#FFFFFF', // Cards and surfaces
        elevated: '#F0F0F0', // Subtle raised / hover surface
        line: '#E5E5E5', // Borders and dividers
        'line-strong': '#CCCCCC', // Stronger interactive borders
        // Primary action & highlight tokens mapped to crisp Black
        electric: {
          DEFAULT: '#000000',
          hover: '#333333',
          soft: '#444444',
          deep: '#1A1A1A',
        },
        lime: {
          DEFAULT: '#000000',
          hover: '#333333',
          soft: '#444444',
          deep: '#1A1A1A',
        },
        ivory: {
          DEFAULT: '#111111', // Primary text
          dim: '#666666', // Secondary text
        },
        muted: '#767676', // Accessible muted text (>= 4.5:1 on white)
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(0, 0, 0, 0.04)',
        'card-hover': '0 6px 20px rgba(0, 0, 0, 0.07)',
      },
      borderRadius: {
        '2xl': '0.875rem',
      },
    },
  },
  plugins: [],
};
