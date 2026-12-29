/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        // Official SyllabusSync Design System: Obsidian + Electric Violet + Neon Lime + Warm Ivory
        obsidian: '#111116',
        surface: '#16161E',
        card: '#1C1C26',
        elevated: '#242432',
        line: '#2B2B3B',
        'line-strong': '#3D3D54',
        electric: {
          DEFAULT: '#9673FF',
          hover: '#AA8BFF',
          soft: '#BFA9FF',
          deep: '#6A47E5',
        },
        lime: {
          DEFAULT: '#C4F36B',
          hover: '#D2F884',
          soft: '#DCFA9E',
          deep: '#98C446',
        },
        ivory: {
          DEFAULT: '#F4F0E8',
          dim: '#DCD6CA',
        },
        muted: '#ACA8A0',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      boxShadow: {
        card: '0 8px 30px rgba(0, 0, 0, 0.35)',
        'card-hover': '0 14px 40px rgba(0, 0, 0, 0.45), 0 0 0 1px rgba(150, 115, 255, 0.22)',
        'glow-violet': '0 0 28px rgba(150, 115, 255, 0.28)',
        'glow-lime': '0 0 24px rgba(196, 243, 107, 0.22)',
      },
      borderRadius: {
        '2xl': '1rem',
      },
    },
  },
  plugins: [],
};
