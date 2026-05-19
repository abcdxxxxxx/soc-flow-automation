
void relu(int* x, int n) {
    for (int i = 0; i < n; i++)
        if (x[i] < 0) x[i] = 0;
}
void _start() { while(1); }
