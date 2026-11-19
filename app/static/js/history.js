import {$, api, card, esc, localDate, needLogin, notice, nutritionTotals} from './core.js?v=20261119-4';

export function initHistory() {
  $('#load-history').addEventListener('click', async () => {
    if (!needLogin()) return;
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    try {
      const data = await api('/api/logged-meals?end=' + localDate(yesterday));
      const byDay = {};
      data.meals.forEach(meal => {
        byDay[meal.planned_for] = byDay[meal.planned_for] || [];
        byDay[meal.planned_for].push(meal);
      });
      const days = Object.keys(byDay).sort().reverse();
      $('#history-results').innerHTML = days.length ? days.map(day => {
        const meals = byDay[day];
        const totals = nutritionTotals(meals);
        const entries = meals.map(meal => {
          const label = meal.status === 'eaten' ? 'Eaten (' + meal.consumed_servings + ' servings)' :
            meal.status === 'skipped' ? 'Not eaten' : 'Planned, no decision recorded';
          return '<div class="history-entry"><div class="status-pill status-' + esc(meal.status) + '">' +
            esc(label) + '</div>' + card(
              {nutrition: meal.nutrition, score: meal.score, grade: meal.grade},
              meal.title + ' · ' + meal.meal_type, meal.source_type
            ) + '</div>';
        }).join('');
        const heading = new Date(day + 'T00:00:00').toLocaleDateString(undefined, {
          weekday: 'long', year: 'numeric', month: 'long', day: 'numeric'
        });
        return '<section class="history-day"><h3>' + heading +
          '</h3><p>Calories from meals marked eaten: <b>' + Math.round(totals.calories) +
          '</b></p><div class="cards">' + entries + '</div></section>';
      }).join('') : '<p>No meal plans saved before today.</p>';
    } catch (error) { notice(error.message); }
  });

  $('#history-results').addEventListener('click', async event => {
    const button = event.target.closest('.delete');
    if (!button) return;
    try {
      await api('/api/logged-meals/' + button.dataset.id, {method: 'DELETE'});
      $('#load-history').click();
      notice('Meal deleted.');
    } catch (error) { notice(error.message); }
  });

  $('#load-summary').addEventListener('click', async () => {
    if (!needLogin()) return;
    try {
      const data = await api('/api/summary');
      $('#summary').innerHTML = '<div class="result">This week: <b>' +
        data.weekly_counts.eaten + '</b> eaten, <b>' + data.weekly_counts.skipped +
        '</b> not eaten, <b>' + data.weekly_counts.planned +
        '</b> still planned. Average score of eaten meals: <b>' +
        (data.weekly_average_score || '—') + '</b>.</div>';
    } catch (error) { notice(error.message); }
  });
}
