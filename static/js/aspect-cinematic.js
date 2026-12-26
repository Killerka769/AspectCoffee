/* Морфинг иконок работает везде. */
(function () {
  "use strict";

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (!reduce) initMorph();

  function initMorph() {
    var cartTimer = 0;

    function popCart() {
      var button = document.querySelector(".header-cart__btn");
      if (!button) return;
      button.classList.remove("is-cart-ack");
      void button.offsetWidth;
      button.classList.add("is-cart-ack");
      window.clearTimeout(cartTimer);
      cartTimer = window.setTimeout(function () {
        button.classList.remove("is-cart-ack");
      }, 820);
    }

    document.body.addEventListener("cartUpdated", function (event) {
      var detail = event.detail || {};
      if (!detail.variantId && !detail.added) return;
      popCart();
    });

    document.body.addEventListener("wishlistAdded", function (event) {
      var heart = event.detail && event.detail.el;
      if (!heart || !heart.isConnected) return;
      heart.classList.remove("is-heartbeat");
      void heart.offsetWidth;
      heart.classList.add("is-heartbeat");
      var bits = heart.querySelectorAll(".aspect-heart-bit");
      bits.forEach(function (bit) { bit.remove(); });
      for (var i = 0; i < 5; i++) {
        var bit = document.createElement("span");
        bit.className = "aspect-heart-bit";
        var angle = (-120 + i * 30) * Math.PI / 180;
        var dist = 16 + i * 3;
        bit.style.setProperty("--dx", (Math.cos(angle) * dist).toFixed(1) + "px");
        bit.style.setProperty("--dy", (Math.sin(angle) * dist).toFixed(1) + "px");
        heart.appendChild(bit);
      }
      window.setTimeout(function () {
        heart.classList.remove("is-heartbeat");
        heart.querySelectorAll(".aspect-heart-bit").forEach(function (bit) { bit.remove(); });
      }, 720);
    });
  }
})();
