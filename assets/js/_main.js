/* ==========================================================================
   jQuery plugin settings and other scripts
   ========================================================================== */

document.addEventListener('DOMContentLoaded', function () {
  fitvids();

  // The header scrolls with the page, so anchors need no fixed-header offset.
  $('a').smoothScroll({ offset: 0 });

  // add lightbox class to all image links
  $("a[href$='.jpg'],a[href$='.jpeg'],a[href$='.JPG'],a[href$='.png'],a[href$='.gif']").addClass("image-popup");

  document.querySelectorAll('.page__content table').forEach(function (table) {
    // Scroll a wrapper so the table keeps its native layout and semantics.
    var wrapper = document.createElement('div');
    wrapper.className = 'table-scroll';
    wrapper.tabIndex = 0;
    table.parentNode.insertBefore(wrapper, table);
    wrapper.appendChild(table);
  });

  function updateInlineMathOverflow() {
    document.querySelectorAll('.page__content mjx-container[jax="CHTML"]:not([display="true"])').forEach(function (container) {
      var math = container.querySelector('mjx-math');
      var content = container.closest('.page__content');
      var parentWidth = container.parentElement.clientWidth || content.clientWidth;
      var availableWidth = Math.min(parentWidth, content.clientWidth);

      // Leave normal inline formulas on their original typographic baseline.
      container.classList.toggle('math-overflow', availableWidth > 0 && math && math.getBoundingClientRect().width > availableWidth);
    });
  }

  window.addEventListener('load', function () {
    // MathJax 3 typesetting finishes asynchronously, after its script loads.
    // https://docs.mathjax.org/en/v3.2/web/typeset.html
    if (window.MathJax && window.MathJax.startup) {
      window.MathJax.startup.promise.then(function () {
        updateInlineMathOverflow();
        window.addEventListener('resize', updateInlineMathOverflow);
      });
    }
  });

});
