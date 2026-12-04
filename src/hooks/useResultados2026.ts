// SIGEL — Hook de la pestaña de resultados seccionales 2026 (una descarga por sesión).
import { useQuery } from '@tanstack/react-query';
import { cargarResultados2026 } from '@/services/resultados-2026';

export function useResultados2026() {
  return useQuery({
    queryKey: ['resultados-seccionales-2026'],
    queryFn: cargarResultados2026,
    staleTime: Infinity,
  });
}
