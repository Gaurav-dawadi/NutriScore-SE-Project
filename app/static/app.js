const $ = (s) => document.querySelector(s);

const fields = {calories:'Calories', protein_g:'Protein (g)', carbohydrates_g:'Carbs (g)', fat_g:'Fat (g)', sugar_g:'Sugar (g)', sodium_mg:'Sodium (mg)'};

let me = null, ingredients = [], picked = [], authPanelOpen = false;
let activeSlide = 0, carouselTimer = null;

async function api(path, options = {}) {
  const r = await fetch(path, {credentials:'same-origin', ...options});

  const json = (r.headers.get('content-type') || '').includes('json');

  const data = json ? await r.json() : await r.text();

  if (!r.ok) throw new Error(data.detail || data.message || 'Request failed.');

  return data;

}
const post = (body) => ({method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});

function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 }
function notice(text) { const n=$('#notice');
 n.textContent=text;
 n.classList.add('show');
 setTimeout(()=>n.classList.remove('show'),3200);
 }
function card(item, title, subtitle) {
  const n=(item.nutrition && item.nutrition.per_serving) || item;

  const rating=item.rating || item;
  const isPartner=me && me.role==='partner';
  const status=isPartner && item.status
    ? '<div class="status-pill status-'+esc(item.status)+'">'+esc(item.status)+'</div>'
    : '';
  const planButton=item.id && me && me.role==='diner'
    ? '<button class="log-restaurant" data-id="'+item.id+'" data-name="'+esc(item.name)+'">Add to daily plan</button>'
    : '';

  let stats='';
 Object.keys(fields).forEach(k=>{stats+='<span>'+fields[k]+'<br><b>'+Number(n[k]||0).toFixed(k==='calories'||k==='sodium_mg'?0:1)+'</b></span>';
});

  const reasons=(rating.factors||[]).concat(rating.warnings||[]).map(esc).join('<br>');
  const photo=item.image_url
    ? '<img class="menu-photo" src="'+esc(item.image_url)+'" alt="Photo of '+esc(item.name||title||'food')+'" loading="lazy">'
    : '';
  const ingredientText=item.ingredients
    ? '<p class="ingredients"><b>Ingredients:</b> '+esc(item.ingredients)+'</p>'
    : '';

  return '<article class="card">'+photo+'<b class="grade">'+esc(rating.grade||'—')+'</b><h3>'+esc(title||item.name)+'</h3><div class="muted">'+esc(subtitle||item.restaurant_name||'Home-cooked meal')+' · Estimate</div>'+status+'<p class="score">Score: <b>'+esc(rating.score||'—')+'/10</b></p><div class="nutrients">'+stats+'</div>'+ingredientText+'<div class="factors">'+(reasons||'Based on recorded nutrition values.')+'</div>'+planButton+'</article>';

}
async function loadMenu(search) { const d=await api('/api/menu-items?search='+encodeURIComponent(search||''));
 const emptyMessage=me&&me.role==='partner'
   ?'No menu items have been submitted by this restaurant yet.'
   :'No menu items found.';
 const rendered=d.menu_items.length?d.menu_items.map(x=>card(x)).join(''):'<p class="muted">'+emptyMessage+'</p>';
 $('#menu-results').innerHTML=rendered;
 $('#guest-restaurant-results').innerHTML=d.menu_items.length?rendered:'<p class="muted">No restaurant meals are available yet.</p>';
 }
async function refreshMe() {
  const d=await api('/api/me');
 const wasSignedIn=!!me;
 me=d.user;
 $('#account').textContent=me?me.display_name:'';
 $('#account').classList.toggle('hidden',!me);

  $('#nav-login').classList.toggle('hidden',!!me);
 $('#nav-signup').classList.toggle('hidden',!!me);
 $('#logout').classList.toggle('hidden',!me);
 $('#auth-panel').classList.toggle('hidden',!!me||!authPanelOpen);
 $('#guest-home').classList.toggle('hidden',!!me);
 $('#app-tabs').classList.toggle('hidden',!me);
 $('#app-footer').classList.toggle('hidden',!me);

  document.querySelectorAll('.requires-login').forEach(element => {
    element.classList.toggle('auth-hidden', !me);
  });
  document.querySelectorAll('.role-tab').forEach(t=>t.classList.toggle('hidden',!me||(t.dataset.view==='partner'&&me.role!=='partner')||(t.dataset.view==='admin'&&me.role!=='admin')));
  document.querySelectorAll('.diner-only').forEach(section=>section.classList.toggle('role-hidden',!!me&&me.role!=='diner'));

  if (!me) {
    document.querySelectorAll('.view').forEach(view => view.classList.add('hidden'));
    startCarousel();
  } else if (!wasSignedIn) {
    if(carouselTimer){clearInterval(carouselTimer);carouselTimer=null;}
    showView('restaurants');
  }

  if(me&&me.role==='diner') {
    await loadProfile();
    await loadPlan();
  }
  await loadMenu();

}
async function loadProfile() { const d=await api('/api/profile');
 $('#profile-form [name=display_name]').value=d.user.display_name;
 document.querySelectorAll('#profile-form input[type=checkbox]').forEach(b=>b.checked=d.user.goals.includes(b.value));
 }
function needLogin() { if(!me){notice('Sign in to use this feature.');
return false;
}return true;
 }
function needDiner() {
  if (!me) {
    notice('Sign in with a diner account to add meals to your daily plan.');
    return false;
  }
  if (me.role !== 'diner') {
    notice('Only diner accounts can add meals to a daily plan.');
    return false;
  }
  return true;
}
function showView(viewName) {
  const selectedTab = document.querySelector('.tab[data-view="' + viewName + '"]');
  if (!selectedTab) return;
  document.querySelectorAll('.tab').forEach(tab => tab.classList.toggle('active', tab === selectedTab));
  document.querySelectorAll('.view').forEach(view => view.classList.toggle('hidden', view.id !== viewName));
}
function openAuth(mode) {
  authPanelOpen=true;
  $('#auth-panel').classList.remove('hidden');
  $('#diner-signup').open=mode==='signup';
  $('#partner-signup').open=false;
  $('#auth-panel').scrollIntoView({behavior:'smooth',block:'start'});
  const target=mode==='signup'?'#register-form input[name=display_name]':'#login-form input[name=email]';
  setTimeout(()=>$(target).focus({preventScroll:true}),180);
}
function setCarouselSlide(index) {
  const slides=[...document.querySelectorAll('.carousel-slide')];
  const dots=[...document.querySelectorAll('.carousel-dot')];
  if(!slides.length)return;
  activeSlide=(index+slides.length)%slides.length;
  slides.forEach((slide,i)=>{
    slide.classList.toggle('active',i===activeSlide);
    slide.setAttribute('aria-hidden',i===activeSlide?'false':'true');
  });
  dots.forEach((dot,i)=>{
    dot.classList.toggle('active',i===activeSlide);
    dot.setAttribute('aria-current',i===activeSlide?'true':'false');
  });
}
function startCarousel() {
  if(carouselTimer)clearInterval(carouselTimer);
  carouselTimer=null;
  if(window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
  carouselTimer=setInterval(()=>setCarouselSlide(activeSlide+1),6500);
}
async function loadIngredients() { const d=await api('/api/ingredients');
 ingredients=d.ingredients;
 $('#ingredient-select').innerHTML=ingredients.map(i=>'<option value="'+i.id+'">'+esc(i.name)+' ('+esc(i.category)+')</option>').join('');
 }
function drawIngredients(){ $('#ingredient-list').innerHTML=picked.map((x,i)=>'<li>'+esc(x.name)+' — '+x.grams+' g <button class="secondary remove" data-i="'+i+'">Remove</button></li>').join('');
 }
async function calculate() {
  if(!picked.length) throw new Error('Add at least one ingredient first.');

  const d=await api('/api/calculate',post({ingredients:picked.map(x=>({ingredient_id:x.ingredient_id,grams:x.grams})),servings:Number($('#servings').value||1)}));

  $('#meal-result').innerHTML='<div class="result">'+card(d,'Meal estimate')+'</div>';
 return d;

}
function localDate(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return year + '-' + month + '-' + day;
}
function selectedPlanDate() {
  return $('#plan-date').value || localDate(new Date());
}
function nutritionTotals(meals) {
  return meals.filter(meal => meal.status === 'eaten').reduce((totals, meal) => {
    const serving = meal.nutrition.per_serving || {};
    const count = Number(meal.consumed_servings || 1);
    Object.keys(fields).forEach(key => {
      totals[key] += Number(serving[key] || 0) * count;
    });
    return totals;
  }, Object.fromEntries(Object.keys(fields).map(key => [key, 0])));
}
async function loadPlan() {
  if (!needLogin()) return;
  const date = selectedPlanDate();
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
  } catch (error) {
    notice(error.message);
  }
}
$('#menu-search').addEventListener('submit',async e=>{e.preventDefault();
try{await loadMenu(new FormData(e.currentTarget).get('search'));
}catch(x){notice(x.message);
}});

$('#nav-login').addEventListener('click',()=>openAuth('login'));
$('#nav-signup').addEventListener('click',()=>openAuth('signup'));
$('#auth-close').addEventListener('click',()=>{authPanelOpen=false;$('#auth-panel').classList.add('hidden');});
document.querySelectorAll('[data-open-auth]').forEach(button=>button.addEventListener('click',()=>openAuth(button.dataset.openAuth)));

$('#carousel-prev').addEventListener('click',()=>{setCarouselSlide(activeSlide-1);startCarousel();});
$('#carousel-next').addEventListener('click',()=>{setCarouselSlide(activeSlide+1);startCarousel();});
$('#carousel-dots').addEventListener('click',event=>{
  const dot=event.target.closest('[data-slide-to]');
  if(!dot)return;
  setCarouselSlide(Number(dot.dataset.slideTo));
  startCarousel();
});
$('.carousel').addEventListener('mouseenter',()=>{if(carouselTimer){clearInterval(carouselTimer);carouselTimer=null;}});
$('.carousel').addEventListener('mouseleave',()=>{if(!me)startCarousel();});
$('.carousel').addEventListener('focusin',()=>{if(carouselTimer){clearInterval(carouselTimer);carouselTimer=null;}});
$('.carousel').addEventListener('focusout',event=>{if(!me&&!$('.carousel').contains(event.relatedTarget))startCarousel();});

$('#newsletter-form').addEventListener('submit',event=>{
  event.preventDefault();
  event.currentTarget.reset();
  notice('Thanks! Newsletter sign-up is a demo and your email was not saved.');
});

$('#menu-results').addEventListener('click',async e=>{const b=e.target.closest('.log-restaurant');
if(!b||!needDiner())return;
try{await api('/api/logged-meals',post({source_type:'restaurant',meal_type:$('#meal-type').value,title:b.dataset.name,menu_item_id:Number(b.dataset.id),planned_for:selectedPlanDate(),consumed_servings:Number($('#planned-servings').value||1),repeat_daily:$('#repeat-daily').checked}));
notice('Meal added to the daily plan.');
await loadPlan();
}catch(x){notice(x.message);
}});

$('#add-ingredient').addEventListener('click',()=>{const item=ingredients.find(i=>i.id===Number($('#ingredient-select').value));
const grams=Number($('#ingredient-grams').value);
if(!item||grams<=0)return notice('Enter a positive amount.');
picked.push({ingredient_id:item.id,name:item.name,grams});
drawIngredients();
});

$('#ingredient-list').addEventListener('click',e=>{const b=e.target.closest('.remove');
if(!b)return;
picked.splice(Number(b.dataset.i),1);
drawIngredients();
});

$('#calculate').addEventListener('click',async()=>{try{await calculate();
}catch(x){notice(x.message);
}});

$('#log-home').addEventListener('click',async()=>{if(!needDiner())return;
try{await calculate();
const title=$('#meal-title').value.trim();
if(!title)return notice('Enter a meal name.');
await api('/api/logged-meals',post({source_type:'home-cooked',meal_type:$('#meal-type').value,title,servings:Number($('#servings').value||1),ingredients:picked.map(x=>({ingredient_id:x.ingredient_id,grams:x.grams})),planned_for:selectedPlanDate(),consumed_servings:Number($('#planned-servings').value||1),repeat_daily:$('#repeat-daily').checked}));
notice('Meal added to the daily plan.');
await loadPlan();
}catch(x){notice(x.message);
}});

$('#save-recipe').addEventListener('click',async()=>{if(!needLogin())return;
const title=$('#meal-title').value.trim();
if(!title)return notice('Enter a recipe name.');
try{await api('/api/recipes',post({name:title,servings:Number($('#servings').value||1),ingredients:picked.map(x=>({ingredient_id:x.ingredient_id,grams:x.grams}))}));
notice('Recipe saved.');
}catch(x){notice(x.message);
}});

$('#login-form').addEventListener('submit',async e=>{e.preventDefault();
try{await api('/api/auth/login',post(Object.fromEntries(new FormData(e.currentTarget))));
authPanelOpen=false;
await refreshMe();
notice('Signed in.');
}catch(x){notice(x.message);
}});

$('#register-form').addEventListener('submit',async e=>{e.preventDefault();
try{await api('/api/auth/register',post(Object.fromEntries(new FormData(e.currentTarget))));
authPanelOpen=false;
await refreshMe();
notice('Account created.');
}catch(x){notice(x.message);
}});

$('#partner-register-form').addEventListener('submit',async e=>{e.preventDefault();
try{await api('/api/auth/register-partner',post(Object.fromEntries(new FormData(e.currentTarget))));
authPanelOpen=false;
await refreshMe();
notice('Partner account created.');
}catch(x){notice(x.message);
}});

$('#logout').addEventListener('click',async()=>{try{await api('/api/auth/logout',{method:'POST'});
authPanelOpen=false;
await refreshMe();
notice('Signed out.');
}catch(x){notice(x.message);
}});

$('#profile-form').addEventListener('submit',async e=>{e.preventDefault();
if(!needLogin())return;
const goals=[...document.querySelectorAll('#profile-form input[type=checkbox]:checked')].map(b=>b.value);
try{await api('/api/profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({display_name:$('#profile-form [name=display_name]').value,goals})});
await refreshMe();
notice('Goals saved.');
}catch(x){notice(x.message);
}});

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
      await api('/api/recurring-meals/' + stopButton.dataset.id + '/stop', {method:'POST'});
      notice('Daily repeat stopped.');
    } else if (deleteButton) {
      await api('/api/logged-meals/' + mealId, {method:'DELETE'});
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
        method:'PATCH',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(update)
      });
      notice(status === 'eaten' ? 'Marked as eaten.' : 'Marked as not eaten.');
    }
    await loadPlan();
  } catch (error) {
    notice(error.message);
  }
});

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
            {nutrition:meal.nutrition, score:meal.score, grade:meal.grade},
            meal.title + ' · ' + meal.meal_type,
            meal.source_type
          ) + '</div>';
      }).join('');
      const heading = new Date(day + 'T00:00:00').toLocaleDateString(undefined, {
        weekday:'long', year:'numeric', month:'long', day:'numeric'
      });
      return '<section class="history-day"><h3>' + heading +
        '</h3><p>Calories from meals marked eaten: <b>' + Math.round(totals.calories) +
        '</b></p><div class="cards">' + entries + '</div></section>';
    }).join('') : '<p>No meal plans saved before today.</p>';
  } catch (error) {
    notice(error.message);
  }
});

$('#history-results').addEventListener('click', async event => {
  const button = event.target.closest('.delete');
  if (!button) return;
  try {
    await api('/api/logged-meals/' + button.dataset.id, {method:'DELETE'});
    $('#load-history').click();
    notice('Meal deleted.');
  } catch (error) {
    notice(error.message);
  }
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
  } catch (error) {
    notice(error.message);
  }
});

const labels={calories:'Calories',protein_g:'Protein g',carbohydrates_g:'Carbohydrates g',fat_g:'Fat g',sugar_g:'Sugar g',sodium_mg:'Sodium mg'};

$('.nutrient-inputs').innerHTML=Object.keys(labels).map(k=>'<input name="'+k+'" type="number" min="0" step="0.1" placeholder="'+labels[k]+' per serving">').join('');

$('#partner-form').addEventListener('submit',async e=>{e.preventDefault();
const partnerForm=e.currentTarget,form=new FormData(partnerForm),nutrition={};
document.querySelectorAll('.nutrient-inputs input').forEach(i=>nutrition[i.name]=Number(i.value||0));
const body=Object.fromEntries(form);
const imageFile=form.get('image');
delete body.image;
body.vegetarian=form.has('vegetarian');
body.nutrition=nutrition;
try{
if(imageFile&&imageFile.size){
if(imageFile.size>2*1024*1024)throw new Error('Food images must be 2 MB or smaller.');
body.image_data=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Could not read the selected food image.'));reader.readAsDataURL(imageFile);});
}
const d=await api('/api/partner/menu-items',post(body));
partnerForm.reset();
if(partnerImagePreviewUrl){URL.revokeObjectURL(partnerImagePreviewUrl);partnerImagePreviewUrl=null;}
$('#partner-image-preview').removeAttribute('src');
$('#partner-image-preview').classList.add('hidden');
$('#menu-search').reset();
showView('restaurants');
try{
await loadMenu();
notice(d.message||'Submitted for administrator review.');
}catch(refreshError){
notice('The item was submitted, but the restaurant meal list could not be refreshed. '+refreshError.message);
}
}catch(x){notice(x.message);
}});

let partnerImagePreviewUrl=null;
$('#partner-image').addEventListener('change',event=>{
const file=event.currentTarget.files[0],preview=$('#partner-image-preview');
if(partnerImagePreviewUrl){URL.revokeObjectURL(partnerImagePreviewUrl);partnerImagePreviewUrl=null;}
if(!file){preview.removeAttribute('src');preview.classList.add('hidden');return;}
if(file.size>2*1024*1024){event.currentTarget.value='';preview.removeAttribute('src');preview.classList.add('hidden');notice('Food images must be 2 MB or smaller.');return;}
partnerImagePreviewUrl=URL.createObjectURL(file);preview.src=partnerImagePreviewUrl;preview.classList.remove('hidden');
});

$('#pending-load').addEventListener('click',async()=>{try{const d=await api('/api/admin/menu-items/pending');
$('#admin-results').innerHTML=d.menu_items.map(i=>'<div class="card">'+(i.image_url?'<img class="menu-photo" src="'+esc(i.image_url)+'" alt="Photo of '+esc(i.name)+'">':'')+'<h3>'+esc(i.name)+'</h3>'+esc(i.restaurant_name)+'<p class="ingredients"><b>Ingredients:</b> '+esc(i.ingredients_text||'Not provided')+'</p><p><button data-id="'+i.id+'" data-decision="approved">Approve</button> <button class="secondary" data-id="'+i.id+'" data-decision="rejected">Reject</button></p></div>').join('')||'<p>No pending items.</p>';
}catch(x){notice(x.message);
}});

$('#admin-results').addEventListener('click',async e=>{const b=e.target.closest('[data-decision]');
if(!b)return;
try{await api('/api/admin/menu-items/'+b.dataset.id+'/review',post({decision:b.dataset.decision}));
$('#pending-load').click();
notice('Review saved.');
}catch(x){notice(x.message);
}});

$('#users-load').addEventListener('click',async()=>{try{const d=await api('/api/admin/users');
$('#admin-results').innerHTML=d.users.map(u=>'<div class="card">'+esc(u.display_name)+' · '+esc(u.email)+' · '+esc(u.role)+' · '+esc(u.status)+'</div>').join('');
}catch(x){notice(x.message);
}});

$('#reports-load').addEventListener('click',async()=>{try{const d=await api('/api/admin/reports');
$('#admin-results').innerHTML=d.reports.map(r=>'<div class="card">'+esc(r.status)+' · '+esc(r.description)+'</div>').join('')||'<p>No reports.</p>';
}catch(x){notice(x.message);
}});

$('#ingredient-import').addEventListener('submit',async e=>{e.preventDefault();
try{const d=await api('/api/admin/ingredients/import',{method:'POST',body:new FormData(e.currentTarget)});
notice(d.message);
await loadIngredients();
}catch(x){notice(x.message);
}});

document.querySelectorAll('.tab').forEach(b=>b.addEventListener('click',()=>{if(b.classList.contains('requires-login')&&!needLogin())return;
showView(b.dataset.view);
if(b.dataset.view==='plan') loadPlan();
if(b.dataset.view==='history') $('#load-history').click();
}));

$('#plan-date').value = localDate(new Date());
(async()=>{try{await refreshMe();
await loadIngredients();
}catch(x){notice(x.message);
}})();

