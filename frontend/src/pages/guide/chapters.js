/* Qo'llanma: bo'limlar, boblar va rasmlar — matni chapters.json da (AI yordamchi ham shu fayldan qidiradi:
   backend/apps/ai/guide.py).
   - need: bob kimga ko'rinadi (huquq kalitlari, auth.can bilan). Bo'sh — hamma uchun. admin — faqat ega va Direktor.
   - shot: rasm (public/guide-shots/<id>.jpg). marks — rasmdagi qizil raqamlar, tartibi points bilan bir xil.
     Rasmlar va raqam joylari Playwright skripti bilan QA bazadan olinadi (url, actions, marks — selektorlar).
   Tizimda yo'q narsa yozilmaydi. */
import data from './chapters.json'

export const GROUPS = data.groups
export const CHAPTERS = data.chapters
