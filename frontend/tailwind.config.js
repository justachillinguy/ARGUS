/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: { extend: { colors: { argus: { bg: '#090d17', panel: '#101725', line: '#202c40', muted: '#8290a8', text: '#e8eef9', blue: '#62a8ff', violet: '#a78bfa' } } } },
  plugins: [],
}
