/**
 * Builds static/css/app.css, the offline replacement for the Tailwind Play CDN.
 * Same version the CDN served (3.4.17) and default theme, so pages look identical.
 * Rebuild after changing classes in templates or forms: scripts\build_css.ps1 (Mac: scripts/build_css.sh)
 */
module.exports = {
  content: [
    "./templates/**/*.html",
    "./*/forms.py", // widget classes (INPUT_CLASSES, CHECKBOX_CLASSES)
    "./*/views.py",
  ],
  theme: {
    extend: {},
  },
  plugins: [],
};
