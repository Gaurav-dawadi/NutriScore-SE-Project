import {$, state, notice} from './core.js?v=20261119-10';

export function setCarouselSlide(index) {
  const slides = [...document.querySelectorAll('.carousel-slide')];
  const dots = [...document.querySelectorAll('.carousel-dot')];
  if (!slides.length) return;
  state.activeSlide = (index + slides.length) % slides.length;
  slides.forEach((slide, position) => {
    slide.classList.toggle('active', position === state.activeSlide);
    slide.setAttribute('aria-hidden', position === state.activeSlide ? 'false' : 'true');
  });
  dots.forEach((dot, position) => {
    dot.classList.toggle('active', position === state.activeSlide);
    dot.setAttribute('aria-current', position === state.activeSlide ? 'true' : 'false');
  });
}

export function startCarousel() {
  if (state.carouselTimer) clearInterval(state.carouselTimer);
  state.carouselTimer = null;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  state.carouselTimer = setInterval(() => setCarouselSlide(state.activeSlide + 1), 6500);
}

export function initLanding() {
  $('#carousel-prev').addEventListener('click', () => { setCarouselSlide(state.activeSlide - 1); startCarousel(); });
  $('#carousel-next').addEventListener('click', () => { setCarouselSlide(state.activeSlide + 1); startCarousel(); });
  $('#carousel-dots').addEventListener('click', event => {
    const dot = event.target.closest('[data-slide-to]');
    if (!dot) return;
    setCarouselSlide(Number(dot.dataset.slideTo));
    startCarousel();
  });

  const carousel = $('.carousel');
  carousel.addEventListener('mouseenter', () => {
    if (state.carouselTimer) clearInterval(state.carouselTimer);
    state.carouselTimer = null;
  });
  carousel.addEventListener('mouseleave', () => { if (!state.me) startCarousel(); });
  carousel.addEventListener('focusin', () => {
    if (state.carouselTimer) clearInterval(state.carouselTimer);
    state.carouselTimer = null;
  });
  carousel.addEventListener('focusout', event => {
    if (!state.me && !carousel.contains(event.relatedTarget)) startCarousel();
  });

  $('#newsletter-form').addEventListener('submit', event => {
    event.preventDefault();
    event.currentTarget.reset();
    notice('Thanks! Newsletter sign-up is a demo and your email was not saved.');
  });
}
