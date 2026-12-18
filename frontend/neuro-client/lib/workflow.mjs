export const rubrics=['Промпт дня','До/после','Разбор приёма','Этика и антифейк'];
export const criteria=['Пример безопасен и не содержит чужих данных','Факты и числа совпадают с исходником','Промпт повторно проверен на учебном вводе','Ответ и ограничения описаны без обещания гарантии','Есть понятный шаг проверки и маркировка ИИ'];
export function inspectDraft(d){
 const errors=[];
 for(const [key,label,max] of [['title','Заголовок',150],['input','Учебный ввод',5000],['prompt','Промпт',6000],['answer','Пример ответа',8000],['check','Шаг проверки',2000]]){
  if(typeof d[key]!=='string'||!d[key].trim())errors.push('Заполните: '+label);
  else if(d[key].length>max)errors.push(label+': превышен объём');
 }
 if(!rubrics.includes(d.rubric))errors.push('Выберите рубрику');
 const s=[d.title,d.input,d.prompt,d.answer,d.check].join(' ');
 if(/[\w.+-]+@[\w.-]+\.[a-z]{2,}/i.test(s)||/(?:\+7|8)[\s()-]*\d[\d\s()-]{8,}\d/.test(s))errors.push('Удалите контакты из публичного текста');
 if(d.sourceUrl && !/^https:\/\/[^\s]+$/.test(d.sourceUrl))errors.push('Источник: нужна полная HTTPS-ссылка');
 if(s.includes('<script')||s.includes('javascript:'))errors.push('Недопустимый фрагмент кода');
 return errors;
}
export function nextApproval(card,checks){
 if(card.status!=='draft')throw new Error('Сначала сохраните черновик');
 if(!card.evidence)throw new Error('Сохраните промпт и исходный ответ ИИ');
 const err=inspectDraft(JSON.parse(card.data));
 if(err.length)throw new Error(err.join('. '));
 if(!Array.isArray(checks)||checks.length!==criteria.length||checks.some(x=>x!==true))throw new Error('Проверьте все критерии одобрения');
 return card.version;
}
export function normalizedTask(t){return t.toLowerCase().replace(/\s+/g,' ').trim();}
