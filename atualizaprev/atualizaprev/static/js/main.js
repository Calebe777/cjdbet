// AtualizaPrev — main.js

// Auto-hide flash messages
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.flash, .alert').forEach(el => {
    setTimeout(() => {
      el.style.transition = 'opacity 0.5s';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 500);
    }, 5000);
  });
});

// WhatsApp mask
const wpInput = document.querySelector('input[name="whatsapp"]');
if (wpInput) {
  wpInput.addEventListener('input', function () {
    let v = this.value.replace(/\D/g, '').slice(0, 11);
    if (v.length >= 3) v = v.slice(0, 2) + ' ' + v.slice(2);
    if (v.length >= 10) v = v.slice(0, 9) + '-' + v.slice(9);
    this.value = v;
  });
}
