import {$, api, card, esc, needLogin, notice, nutritionTotals} from './core.js?v=20261119-3';

export async function loadPlan() {
  if (!needLogin()) return;
  const date = $('#plan-date').value;
  try {
    const data = await api('/api/logged-meals?start=' + date + '&end=' + date);
    const meals = data.meals;
    const totals = nutritionTotals(meals);
    const eaten = meals.filter(meal => meal.status === 'eaten').length;
    const skipped = meals.filter(meal => meal.status === 'skipped').length;
    const planned = meals.filter(meal => meal.status === 'planned').length;
    $('#day-summary').innerHTML = '<b>' + eaten + '</b> eaten · <b>' + skipped +
      '</b> not eaten · <b>' + planned + '</b> still planned<br>Eaten calories: <b>' +
      Math.round(totals.calories) + '</b>';

    $('#plan-results').innerHTML = meals.length ? meals.map(meal => {
      const status = meal.status === 'skipped' ? 'Not eaten' : meal.status;
      const repetitionControl = meal.recurring_meal_id
        ? '<button class="secondary stop-repeat" data-id="' + meal.recurring_meal_id + '">Stop repeating</button>'
        : '<button class="secondary delete-plan" data-id="' + meal.id + '">Remove</button>';
      return '<div class="plan-entry">' + card(
        {nutrition: meal.nutrition, score: meal.score, grade: meal.grade},
        meal.title + ' · ' + meal.meal_type,
        meal.source_type + ' · ' + meal.data_source
      ) + '<div class="plan-actions"><span class="status-pill status-' + esc(meal.status) + '">' +
        esc(status) + '</span><button class="mark-eaten" data-id="' + meal.id +
        '" data-servings="' + meal.consumed_servings + '">I ate this</button>' +
        '<button class="secondary mark-skipped" data-id="' + meal.id + '">I did not eat this</button>' +
        repetitionControl + '</div></div>';
    }).join('') : '<p>No meals planned for this day. Add a restaurant meal or build one.</p>';
  } catch (error) { notice(error.message); }
}

export function initPlan() {
  $('#load-plan').addEventListener('click', loadPlan);
  $('#plan-date').addEventListener('change', loadPlan);
  $('#plan-results').addEventListener('click', async event => {
    const eatenButton = event.target.closest('.mark-eaten');
    const skippedButton = event.target.closest('.mark-skipped');
    const deleteButton = event.target.closest('.delete-plan');
    const stopButton = event.target.closest('.stop-repeat');
    const button = eatenButton || skippedButton || deleteButton || stopButton;
    if (!button) return;
    const mealId = button.dataset.id;
    try {
      if (stopButton) {
        if (!window.confirm('Stop adding this meal to future daily plans?')) return;
        await api('/api/recurring-meals/' + stopButton.dataset.id + '/stop', {method: 'POST'});
        notice('Daily repeat stopped.');
      } else if (deleteButton) {
        await api('/api/logged-meals/' + mealId, {method: 'DELETE'});
        notice('Meal removed from the plan.');
      } else {
        const status = eatenButton ? 'eaten' : 'skipped';
        const update = {status};
        if (status === 'eaten') {
          const amount = window.prompt('How many servings did you eat?', eatenButton.dataset.servings || '1');
          if (amount === null) return;
          update.consumed_servings = Number(amount);
        }
        await api('/api/logged-meals/' + mealId + '/status', {
          method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(update)
        });
        notice(status === 'eaten' ? 'Marked as eaten.' : 'Marked as not eaten.');
      }
      await loadPlan();
    } catch (error) { notice(error.message); }
  });
}
