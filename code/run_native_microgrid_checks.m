function report = run_native_microgrid_checks(inputDir, outputDir, casesFile, referenceFile)
if ~isfolder(outputDir), mkdir(outputDir); end
report = struct;
report.matlab_version = version;
report.matlab_release = version('-release');
report.optimization_license_test = license('test','Optimization_Toolbox');
report.optimization_toolbox_version = ver('optim');
report.linprog_path = which('linprog');
report.optimoptions_path = which('optimoptions');
report.native_solver_available = ~isempty(report.linprog_path);
report.native_solver_executed = false;
report.scope = ['MATLAB reads original attachment 1 and independently builds ' ...
    'its first-question LP, then verifies a Python reference solution. ' ...
    'Representative case matrices are supplied by Python and checked with MATLAB ' ...
    'arithmetic. Native optimization occurs only if linprog is installed.'];
a = readmatrix(fullfile(inputDir,'附件1.xlsx'),'Range','B2:D145','UseExcel',false);
assert(isequal(size(a),[144 3]) && all(isfinite(a),'all'));
p = a(:,1); loadEnergy = a(:,2)/6; pvEnergy = a(:,3)/6;
assert(all(p>0) && all(loadEnergy>=0) && all(pvEnergy>=0));
T=144; N=4*T+1; eta=.9; cap=5000/6;
f=[p;zeros(N-T,1)];
A=spalloc(T,N,3*T); Aeq=spalloc(T,N,4*T);
for t=1:T
    A(t,t)=-1; A(t,T+t)=1; A(t,2*T+t)=-1;
    Aeq(t,3*T+t)=-1; Aeq(t,3*T+t+1)=1;
    Aeq(t,T+t)=-eta; Aeq(t,2*T+t)=1/eta;
end
b=-(loadEnergy-pvEnergy); beq=zeros(T,1);
lb=[zeros(3*T,1);1200*ones(T+1,1)];
ub=[inf(T,1);cap*ones(2*T,1);10800*ones(T+1,1)];
lb(3*T+1)=6000; ub(3*T+1)=6000; lb(end)=6000; ub(end)=6000;
save(fullfile(outputDir,'q1_matlab_independently_built_matrices.mat'), ...
    'f','A','b','Aeq','beq','lb','ub');
xref=readmatrix(referenceFile); xref=xref(:);
assert(numel(xref)==N && all(isfinite(xref)));
q1=struct;
q1.original_attachment_read_with_matlab=true;
q1.matrix_built_independently_in_matlab=true;
q1.reference_solution_origin='Python result, arithmetic rechecked in MATLAB';
q1.reference_objective=f'*xref;
q1.reference_objective_expected_rounded=35126.948589;
q1.reference_objective_difference_from_rounded=abs(q1.reference_objective-35126.948589);
q1.reference_residuals=residuals(xref,A,b,Aeq,beq,lb,ub);
q1.reference_grid_kWh=sum(xref(1:T));
q1.reference_charge_kWh=sum(xref(T+(1:T)));
q1.reference_discharge_kWh=sum(xref(2*T+(1:T)));
q1.reference_initial_soc=xref(3*T+1);
q1.reference_final_soc=xref(end);
q1.reference_simultaneous_charge_discharge_count=sum(xref(T+(1:T))>1e-6 & xref(2*T+(1:T))>1e-6);
assert(q1.reference_residuals.maximum_violation<1e-6);
assert(q1.reference_objective_difference_from_rounded<1e-6);
writeVector(fullfile(outputDir,'q1_python_reference_checked_in_matlab.csv'),xref,T,'Python_reference_checked_in_MATLAB');
q1.native_optimization_executed=false;
if report.native_solver_available
    [x,obj,flag,info]=solveLP(f,A,b,Aeq,beq,lb,ub);
    q1.native_optimization_executed=true;
    q1.native_exitflag=flag; q1.native_output=info;
    q1.native_objective=obj;
    q1.native_residuals=residuals(x,A,b,Aeq,beq,lb,ub);
    q1.native_objective_difference_from_reference=abs(obj-q1.reference_objective);
    q1.native_max_solution_vector_difference_from_reference=max(abs(x-xref));
    assert(flag>0 && q1.native_residuals.maximum_violation<1e-6);
    assert(q1.native_objective_difference_from_reference<1e-4);
    writeVector(fullfile(outputDir,'q1_matlab_native_solution.csv'),x,T,'MATLAB_linprog_solution');
    report.native_solver_executed=true;
else
    q1.native_status='NOT_RUN: linprog function is not installed/on MATLAB path';
end
report.q1=q1;
caseReports={};
if ~isempty(casesFile) && isfile(casesFile)
    supplied=load(casesFile,'cases'); cases=supplied.cases;
    for k=1:numel(cases)
        c=cases{k}; xf=c.python_x(:); f=c.f(:);
        r=struct; r.case_id=c.case_id; r.mode=c.mode; r.date=c.date;
        r.start_slot=c.start_slot;
        r.matrix_origin='Python-exported representative planning LP';
        r.reference_objective_matlab=f'*xf;
        r.reference_objective_python=c.python_objective;
        r.reference_objective_difference=abs(r.reference_objective_matlab-c.python_objective);
        r.reference_residuals=residuals(xf,c.A,c.b(:),c.Aeq,c.beq(:),c.lb(:),c.ub(:));
        assert(r.reference_residuals.maximum_violation<1e-6);
        assert(r.reference_objective_difference<1e-6);
        r.native_optimization_executed=false;
        if report.native_solver_available
            [x,obj,flag,info]=solveLP(f,c.A,c.b(:),c.Aeq,c.beq(:),c.lb(:),c.ub(:));
            r.native_optimization_executed=true; r.native_exitflag=flag;
            r.native_output=info; r.native_objective=obj;
            r.native_residuals=residuals(x,c.A,c.b(:),c.Aeq,c.beq(:),c.lb(:),c.ub(:));
            r.native_objective_difference_from_python=abs(obj-c.python_objective);
            r.native_max_solution_vector_difference_from_python=max(abs(x-xf));
            assert(flag>0 && r.native_residuals.maximum_violation<1e-6);
            assert(r.native_objective_difference_from_python<1e-4);
            report.native_solver_executed=true;
        else
            r.native_status='NOT_RUN: linprog not installed';
        end
        caseReports{k}=r; %#ok<AGROW>
    end
end
report.representative_cases=caseReports;
report.representative_case_count=numel(caseReports);
report.all_arithmetic_checks_passed=true;
if report.native_solver_executed
    report.conclusion='Arithmetic checks and explicitly listed native LP solves completed; no native full rolling backtest is claimed.';
else
    report.conclusion='MATLAB arithmetic checks completed. No MATLAB linprog solve or native rolling backtest was performed.';
end
file=fopen(fullfile(outputDir,'matlab_validation_report.json'),'w','n','UTF-8');
assert(file~=-1); cleaner=onCleanup(@()fclose(file));
fwrite(file,jsonencode(report,'PrettyPrint',true),'char');
clear cleaner
fprintf('MATLAB %s: Q1 reference cost %.12f yuan; %d representative LP arithmetic checks passed; native solves executed=%d.\n', ...
    report.matlab_version,q1.reference_objective,report.representative_case_count,report.native_solver_executed);
end
function r=residuals(x,A,b,Aeq,beq,lb,ub)
r=struct;
r.max_inequality_violation=max([0;A*x-b]);
r.max_equality_residual=max([0;abs(Aeq*x-beq)]);
finiteLower=isfinite(lb); finiteUpper=isfinite(ub);
r.max_lower_bound_violation=max([0;lb(finiteLower)-x(finiteLower)]);
r.max_upper_bound_violation=max([0;x(finiteUpper)-ub(finiteUpper)]);
r.maximum_violation=max([r.max_inequality_violation,r.max_equality_residual, ...
    r.max_lower_bound_violation,r.max_upper_bound_violation]);
end
function [x,obj,flag,info]=solveLP(f,A,b,Aeq,beq,lb,ub)
options=optimoptions('linprog','Display','none');
[x,obj,flag,info]=linprog(f,A,b,Aeq,beq,lb,ub,options);
end
function writeVector(file,x,T,origin)
variable=[repmat("q",T,1);repmat("charge",T,1);repmat("discharge",T,1);repmat("SOC",T+1,1)];
index=[(1:T)';(1:T)';(1:T)';(0:T)'];
value=x(:); source=repmat(string(origin),numel(value),1);
writetable(table(variable,index,value,source),file,'Encoding','UTF-8');
end
