import {$, api, notice, post, showView, state} from './core.js?v=20261119-10';
import {loadMenu} from './menu.js?v=20261119-10';

let partnerProfileComplete = false;

export async function loadPartnerProfile() {
  const data = await api('/api/partner/profile');
  const profile = data.profile || {};
  $('#partner-profile-form [name=about]').value = profile.about || '';
  $('#partner-profile-form [name=location]').value = profile.location || '';
  $('#partner-restaurant-name').textContent = data.display_name;
  partnerProfileComplete = !!(profile.about?.trim() && profile.location?.trim());
  $('#partner-profile-required').classList.toggle('hidden', partnerProfileComplete);
  return partnerProfileComplete;
}

export function initPartnerProfile() {
  $('#partner-profile-form').addEventListener('submit', async event => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await api('/api/partner/profile', {
        method: 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(Object.fromEntries(form))
      });
      await loadPartnerProfile();
      notice('Restaurant profile saved.');
    } catch (error) { notice(error.message); }
  });
}

export function initPartner() {
  const nutrientLabels = {
    calories: 'Calories', protein_g: 'Protein g', carbohydrates_g: 'Carbohydrates g',
    fat_g: 'Fat g', sugar_g: 'Sugar g', sodium_mg: 'Sodium mg'
  };
  $('.nutrient-inputs').innerHTML = Object.keys(nutrientLabels).map(key =>
    '<input name="' + key + '" type="number" min="0" step="0.1" placeholder="' +
    nutrientLabels[key] + ' per serving">'
  ).join('');

  $('#partner-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (!partnerProfileComplete) {
      notice('Complete your restaurant profile before submitting a menu item.');
      showView('partner-profile');
      return;
    }
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const nutrition = {};
    document.querySelectorAll('.nutrient-inputs input').forEach(input => {
      nutrition[input.name] = Number(input.value || 0);
    });
    const body = Object.fromEntries(form);
    const imageFile = form.get('image');
    delete body.image;
    body.vegetarian = form.has('vegetarian');
    body.nutrition = nutrition;

    try {
      if (imageFile && imageFile.size) {
        if (imageFile.size > 2 * 1024 * 1024) throw new Error('Food images must be 2 MB or smaller.');
        body.image_data = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result);
          reader.onerror = () => reject(new Error('Could not read the selected food image.'));
          reader.readAsDataURL(imageFile);
        });
      }
      const response = await api('/api/partner/menu-items', post(body));
      formElement.reset();
      if (state.partnerImagePreviewUrl) URL.revokeObjectURL(state.partnerImagePreviewUrl);
      state.partnerImagePreviewUrl = null;
      $('#partner-image-preview').removeAttribute('src');
      $('#partner-image-preview').classList.add('hidden');
      $('#menu-search').reset();
      showView('restaurants');
      try {
        await loadMenu();
        notice(response.message || 'Submitted for administrator review.');
      } catch (error) {
        notice('The item was submitted, but the restaurant meal list could not be refreshed. ' + error.message);
      }
    } catch (error) { notice(error.message); }
  });

  $('#partner-image').addEventListener('change', event => {
    const file = event.currentTarget.files[0];
    const preview = $('#partner-image-preview');
    if (state.partnerImagePreviewUrl) URL.revokeObjectURL(state.partnerImagePreviewUrl);
    state.partnerImagePreviewUrl = null;
    if (!file) {
      preview.removeAttribute('src');
      preview.classList.add('hidden');
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      event.currentTarget.value = '';
      preview.removeAttribute('src');
      preview.classList.add('hidden');
      notice('Food images must be 2 MB or smaller.');
      return;
    }
    state.partnerImagePreviewUrl = URL.createObjectURL(file);
    preview.src = state.partnerImagePreviewUrl;
    preview.classList.remove('hidden');
  });
}
