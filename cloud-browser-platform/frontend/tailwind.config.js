/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#090b10',
        surface: '#11151f',
        panel: '#161b28',
        border: '#242c3d',
      },
    },
  },
  plugins: [],
};
