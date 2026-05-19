
void matmul(int* A, int* B, int* C, int N) {
    for (int i = 0; i < N; i++)
        for (int j = 0; j < N; j++) {
            int acc = 0;
            for (int k = 0; k < N; k++)
                acc += A[i*N+k] * B[k*N+j];
            C[i*N+j] = acc;
        }
}
void _start() { while(1); }
