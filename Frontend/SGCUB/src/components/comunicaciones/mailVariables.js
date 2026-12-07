import { useRef } from 'react'

export const MAIL_VARIABLES = [
  { token: '{nombre}', help: 'Nombre de quien lee el email: el socio o, si es menor, el familiar que recibe las notificaciones' },
  { token: '{socio}', help: 'Nombre y apellido del socio' },
  { token: '{club}', help: 'Nombre del club' },
]

const KNOWN = new Set(MAIL_VARIABLES.map((variable) => variable.token))
const VARIABLE_PATTERN = /\{\w+\}/g

export const hasVariables = (...texts) => texts.some((text) => (text || '').match(VARIABLE_PATTERN)?.some((token) => KNOWN.has(token)))

export function unknownVariablesError(...texts) {
  const unknown = [...new Set(texts.flatMap((text) => (text || '').match(VARIABLE_PATTERN) || []))].filter((token) => !KNOWN.has(token))
  if (unknown.length === 0) return ''
  return `No existe la variable ${unknown.join(', ')}. Podés usar {nombre}, {socio} o {club}.`
}

export const splitVariables = (text) => (text || '').split(/(\{\w+\})/).map((part) => ({ text: part, variable: KNOWN.has(part) }))

export function useVariableInsertion(fields, defaultField) {
  const elements = useRef({})
  const lastField = useRef(defaultField)

  const bind = (name) => ({
    ref: (element) => {
      elements.current[name] = element
    },
    onFocus: () => {
      lastField.current = name
    },
  })

  const insert = (token) => {
    const name = lastField.current
    const [value, setValue] = fields[name]
    const element = elements.current[name]
    const start = element?.selectionStart ?? value.length
    const end = element?.selectionEnd ?? value.length
    setValue(`${value.slice(0, start)}${token}${value.slice(end)}`)
    requestAnimationFrame(() => {
      element?.focus()
      element?.setSelectionRange(start + token.length, start + token.length)
    })
  }

  return { bind, insert }
}
