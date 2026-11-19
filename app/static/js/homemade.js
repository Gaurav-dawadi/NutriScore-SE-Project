import {$, api, esc} from './core.js?v=20261119-5';

export async function loadHomemadeMeals() {
  const root = $('#homemade-recipes');
  const data = await api('/api/recipes/public');
  root.innerHTML = data.recipes.length ? data.recipes.map(recipe => {
    const photo = recipe.image_url
      ? '<img src="' + esc(recipe.image_url) + '" alt="Photo of ' + esc(recipe.name) + '" loading="lazy">'
      : '<div class="public-recipe-placeholder">Homemade meal</div>';
    return '<a class="public-recipe-card" href="/homemade/' + recipe.id + '">' + photo +
      '<div><span class="idea-label">BY ' + esc(recipe.author.name.toUpperCase()) + '</span><h3>' + esc(recipe.name) + '</h3>' +
      '<p>' + esc(recipe.description || recipe.ingredients_text || 'View the ingredients and nutrition details.') + '</p>' +
      '<span class="public-recipe-score">Score ' + esc(recipe.rating.score) + '/10 · Grade ' + esc(recipe.rating.grade) + '</span></div></a>';
  }).join('') : '<p class="muted">No homemade meals have been shared yet. Sign in to build a meal and share a recipe.</p>';
}

export function initHomemadeMeals() {
  loadHomemadeMeals().catch(error => {
    $('#homemade-recipes').innerHTML = '<p class="muted">Homemade meals could not be loaded: ' + esc(error.message) + '</p>';
  });
}
