#pragma once
/* Identical fail-closed opt-in in freestanding init and libredwood26. */
static int gate112(const char *a) {
    unsigned sample=0,top=0;
    while(*a){
        while(*a==' ')a++;
        const char *p=a;
        while(*a && *a!=' ')a++;
        size_t n=(size_t)(a-p);
        if(n>=7 && !strncmp(p,"sample=",7))return 0;
        if(n>=3 && !strncmp(p,"s2=",3)){
            if(n!=4 || p[3]!='1' || sample++)return 0;
        }
        if(n>=7 && !strncmp(p,"cputop=",7)){
            if(n!=9 || strncmp(p,"cputop=15",9) || top++)return 0;
        }
    }
    return sample==1 && top==1;
}
