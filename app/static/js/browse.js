import {$, api} from './core.js?v=20261208-7';
import {mealSummaryCard} from './meal-card.js?v=20261208-7';

const PAGE = 12;
const homemade = location.pathname.endsWith('/homemade');
let offset = 0;
let busy = false;
let done = false;

$('#browse-title').textContent = homemade ? 'Homemade meals' : 'Restaurant meals';

async function loadMore() {
  if (busy || done) return;
  busy = true;
  $('#browse-retry').classList.add('hidden');
  $('#browse-status').textContent = 'Loading…';
  try {
    const query = '?limit=' + PAGE + '&offset=' + offset;
    const data = await api((homemade ? '/api/recipes/public' : '/api/menu-items') + query);
    const meals = homemade ? data.recipes : data.menu_items;
    $('#browse-results').insertAdjacentHTML('beforeend', meals.map(meal => mealSummaryCard(meal, homemade
      ? {href: '/homemade/' + meal.id, subtitle: meal.author?.name || 'Diner'}
      : {href: '/meals/' + meal.id})).join(''));
    offset += meals.length;
    done = meals.length < PAGE;
    $('#browse-status').textContent = !done ? '' : offset ? 'You’ve reached the end.' : 'No meals found.';
  } catch (error) {
    $('#browse-status').textContent = error.message;
    $('#browse-retry').classList.remove('hidden');
    return;
  } finally { busy = false; }
  // Keep filling a tall screen until the end marker is out of view.
  if (!done && $('#browse-end').getBoundingClientRect().top < innerHeight + 300) loadMore();
}

new IntersectionObserver(entries => { if (entries[0].isIntersecting) loadMore(); }, {rootMargin: '300px'})
  .observe($('#browse-end'));
$('#browse-retry').addEventListener('click', loadMore);
