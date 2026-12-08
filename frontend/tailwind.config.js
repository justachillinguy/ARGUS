/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        argus: {
          bg: '#07080C',
          surface: '#0C0D13',
          panel: '#11131A',
          elevated: '#181923',
          line: '#292630',
          red: '#FF3046',
          vermilion: '#FF592E',
          amber: '#FFAA32',
          gold: '#FFD15C',
          paleGold: '#FFF0B4',
          text: '#F5F2F1',
          muted: '#A6A3AA',
        },
      },
    },
  },
  plugins: [],
}
