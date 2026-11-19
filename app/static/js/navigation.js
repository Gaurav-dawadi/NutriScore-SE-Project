import {$, needLogin, showView} from './core.js?v=20261119-3';
import {loadPlan} from './plan.js?v=20261119-3';

export function initNavigation() {
  document.querySelectorAll('.tab').forEach(button => button.addEventListener('click', () => {
    if (button.classList.contains('requires-login') && !needLogin()) return;
    showView(button.dataset.view);
    if (button.dataset.view === 'plan') loadPlan();
    if (button.dataset.view === 'history') $('#load-history').click();
  }));
}
