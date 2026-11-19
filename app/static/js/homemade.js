import {$, api, esc} from './core.js?v=20261119-10';
import {mealSummaryCard} from './meal-card.js?v=20261119-10';

export async function loadHomemadeMeals() {
  const root = $('#homemade-recipes');
  const data = await api('/api/recipes/public');
  root.innerHTML = data.recipes.length ? data.recipes.map(recipe =>
    mealSummaryCard(recipe, {href: '/homemade/' + recipe.id, subtitle: recipe.author?.name || 'Diner'})
  ).join('') : '<p class="muted">No homemade meals have been shared yet. Sign in to build a meal and share a recipe.</p>';
}

export function initHomemadeMeals() {
  loadHomemadeMeals().catch(error => {
    $('#homemade-recipes').innerHTML = '<p class="muted">Homemade meals could not be loaded: ' + esc(error.message) + '</p>';
  });
}
