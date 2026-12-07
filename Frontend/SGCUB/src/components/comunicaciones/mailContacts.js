export const mailContactsMap = (contacts) => new Map(contacts.map((contact) => [String(contact.socio_id), contact.email]))

export const mailContactOf = (socio, mailContacts) => {
  if (mailContacts) return mailContacts.get(String(socio.socio_id || socio.id)) || ''
  return socio.email && socio.email.includes('@') ? socio.email : ''
}
