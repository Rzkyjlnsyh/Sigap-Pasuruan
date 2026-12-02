/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        sigap: { 50:'#fff5f2', 100:'#ffe8e0', 200:'#ffcdbd', 300:'#ffa88f', 400:'#ff7a57', 500:'#f4502a', 600:'#e03318', 700:'#bc2517', 800:'#972117', 900:'#7b1e18' },
        ink: { light:'#1c1917', dark:'#f5f5f4' },
      },
      fontFamily: { sans: ['"Plus Jakarta Sans"', 'ui-sans-serif', 'system-ui', 'sans-serif'] },
    },
  },
  plugins: [],
}
