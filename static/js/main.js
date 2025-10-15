
// Live theme preview (basic token updates)
document.addEventListener('DOMContentLoaded', () => {
  const gf = document.querySelector('input[name="gradient_from"]');
  const gt = document.querySelector('input[name="gradient_to"]');
  const tc = document.querySelector('input[name="text_color"]');
  const previewRoot = document.documentElement;
  function updatePreview(){
    if(gf) previewRoot.style.setProperty('--from', gf.value || '#14b8a6');
    if(gt) previewRoot.style.setProperty('--to', gt.value || '#06b6d4');
    if(tc) previewRoot.style.setProperty('--text', tc.value || '#ffffff');
  }
  [gf,gt,tc].forEach(el => el && el.addEventListener('input', updatePreview));
  updatePreview();
});

// Drag & drop reorder helper for table rows
function enableRowDrag(tableId, postUrl){
  const table = document.getElementById(tableId);
  if(!table) return;
  let dragging;
  table.querySelectorAll('tbody tr').forEach(row => {
    row.draggable = true;
    row.classList.add('drag-row');
    row.addEventListener('dragstart', e => { dragging = row; e.dataTransfer.effectAllowed = 'move'; });
    row.addEventListener('dragover', e => { e.preventDefault(); const target = e.currentTarget; if(target && target !== dragging){ const rect = target.getBoundingClientRect(); const next = (e.clientY - rect.top)/(rect.bottom-rect.top) > .5; target.parentNode.insertBefore(dragging, next ? target.nextSibling : target); } });
    row.addEventListener('drop', e => { e.preventDefault(); sendOrder(); });
  });
  async function sendOrder(){
    const ids = Array.from(table.querySelectorAll('tbody tr')).map(tr => tr.dataset.id);
    try{
      await fetch(postUrl, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ids})});
    }catch(err){ console.error('reorder failed', err); }
  }
}

// WYSIWYG init (TinyMCE via CDN)
function initWysiwyg(selector){
  if(!window.tinymce){ console.warn('TinyMCE not loaded'); return; }
  tinymce.init({
    selector: selector,
    menubar: false,
    plugins: 'link lists code',
    toolbar: 'undo redo | bold italic underline | bullist numlist | link | code',
    height: 260,
    convert_urls: false
  });
}

// AOS init
document.addEventListener('DOMContentLoaded', () => {
  if (window.AOS) { AOS.init({ once: true, offset: 80 }); }
});

// Swiper init
function initSwipers(){
  if(!window.Swiper) return;
  document.querySelectorAll('.swiper[data-init!="1"]').forEach((el) => {
    new Swiper(el, {
      slidesPerView: 1,
      spaceBetween: 16,
      loop: true,
      breakpoints: { 640:{slidesPerView:2}, 1024:{slidesPerView:3} },
      pagination: { el: el.querySelector('.swiper-pagination'), clickable: true },
      navigation: { nextEl: el.querySelector('.swiper-button-next'), prevEl: el.querySelector('.swiper-button-prev') }
    });
    el.dataset.init = "1";
  });
}
document.addEventListener('DOMContentLoaded', initSwipers);
