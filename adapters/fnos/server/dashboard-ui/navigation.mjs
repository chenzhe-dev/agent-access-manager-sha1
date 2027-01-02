// All pages share one live address card; moving it avoids duplicate controls or stale URLs.
export function createNavigation(root, onChange=()=>{}) {
  const buttons=[...root.querySelectorAll('[data-page]')];
  const panels=[...root.querySelectorAll('[data-panel]')];
  const card=root.querySelector('#address-card');
  function select(page){
    if(!panels.some(panel=>panel.dataset.panel===page))return false;
    for(const panel of panels)panel.hidden=panel.dataset.panel!==page;
    for(const button of buttons){
      if(button.dataset.page===page)button.setAttribute('aria-current','page');
      else button.removeAttribute('aria-current');
    }
    if(page==='network'||page==='overview')root.querySelector('#'+page+'-access').append(card);
    onChange(page);
    return true;
  }
  for(const button of buttons)button.addEventListener('click',()=>select(button.dataset.page));
  for(const button of root.querySelectorAll('[data-go]'))button.addEventListener('click',()=>select(button.dataset.go));
  return {select};
}
