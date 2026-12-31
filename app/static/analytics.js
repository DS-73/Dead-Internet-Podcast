// Vercel serves the analytics endpoint after Web Analytics is enabled.
if (location.hostname.endsWith(".vercel.app")) {
  window.va = window.va || function () {
    (window.vaq = window.vaq || []).push(arguments);
  };
  const script = document.createElement("script");
  script.src = "/_vercel/insights/script.js";
  script.async = true;
  document.head.appendChild(script);
}
