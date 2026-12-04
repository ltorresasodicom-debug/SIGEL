// SIGEL — Hook del directorio parroquial (una provincia por petición, en caché).
import { useQuery } from '@tanstack/react-query';
import { cargarParroquias } from '@/services/parroquias';

/** Pasa `undefined` para no pedir nada (p. ej. en fichas de prefectura). */
export function useParroquias(provincia: string | undefined) {
  return useQuery({
    queryKey: ['parroquias-2026', provincia],
    queryFn: () => cargarParroquias(provincia as string),
    enabled: !!provincia,
    staleTime: Infinity,
  });
}
