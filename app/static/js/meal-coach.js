import {$, api, notice, post, state} from './core.js?v=20261208-5';
import {mealSummaryCard} from './meal-card.js?v=20261208-5';

function clearResponse() {
  $('#meal-coach-response').classList.add('hidden');
  $('#meal-coach-answer').textContent = '';
  $('#meal-coach-recommendations').innerHTML = '';
  $('#meal-coach-disclaimer').textContent = '';
}

function renderResponse(result) {
  $('#meal-coach-answer').textContent = result.answer || 'I could not find a recommendation in the available meal data.';
  $('#meal-coach-recommendations').innerHTML = (result.recommendations || []).map(meal =>
    mealSummaryCard(meal, {href: meal.href, subtitle: meal.restaurant_name || 'Homemade meal'})
  ).join('');
  $('#meal-coach-disclaimer').textContent = result.disclaimer || '';
  $('#meal-coach-response').classList.remove('hidden');
}

export function initMealCoach() {
  const form = $('#meal-coach-form');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!state.me || state.me.role !== 'diner') {
      notice('Sign in with a diner account to use the meal coach.');
      return;
    }
    const question = $('#meal-coach-question').value.trim();
    if (question.length < 2) {
      notice('Enter a question for the meal coach.');
      return;
    }
    const button = $('#ask-meal-coach');
    button.disabled = true;
    button.textContent = 'Thinking…';
    $('#meal-coach-status').textContent = 'Checking your goals and meal options…';
    clearResponse();
    try {
      const result = await api('/api/meal-coach', post({question}));
      renderResponse(result);
      $('#meal-coach-status').textContent = '';
    } catch (error) {
      $('#meal-coach-status').textContent = error.message;
    } finally {
      button.disabled = false;
      button.textContent = 'Ask the meal coach';
    }
  });

  document.querySelectorAll('.coach-prompt').forEach(button => button.addEventListener('click', () => {
    $('#meal-coach-question').value = button.dataset.question || '';
    $('#meal-coach-question').focus();
  }));
}
